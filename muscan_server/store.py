import contextlib,hashlib,json,os,shutil,sqlite3,time,uuid
from datetime import datetime,timezone
from pathlib import Path
from .errors import Problem

ACTIVE=('queued','running','finalizing')
TERMINAL=('succeeded','failed','cancelled','expired')

def timestamp(value):return datetime.fromtimestamp(value,timezone.utc).isoformat().replace('+00:00','Z')

class Store:
    def __init__(self,settings):
        self.settings=settings;self.root=settings.data
        for name in ('work','incoming','results'): (self.root/name).mkdir(parents=True,exist_ok=True)
        with self.db()as c:
            c.executescript('''
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS accounts(owner TEXT PRIMARY KEY,tier TEXT NOT NULL,enabled INT NOT NULL DEFAULT 1);
            CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY,owner TEXT NOT NULL,state TEXT NOT NULL,created REAL NOT NULL,updated REAL NOT NULL,
             finished REAL,input_sha TEXT NOT NULL,bundle TEXT NOT NULL,policy TEXT NOT NULL,cancel INT NOT NULL DEFAULT 0,
             input_deleted REAL,result_sha TEXT,result_bytes INT,error TEXT,pid INT,pid_created REAL,deleted INT NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS keys(owner TEXT,key TEXT,fingerprint TEXT,job TEXT,created REAL,PRIMARY KEY(owner,key));
            CREATE TABLE IF NOT EXISTS rates(owner TEXT,kind TEXT,at REAL);
            CREATE INDEX IF NOT EXISTS job_owner ON jobs(owner,created);
            CREATE INDEX IF NOT EXISTS rates_owner ON rates(owner,kind,at);
            CREATE TABLE IF NOT EXISTS health(singleton INT PRIMARY KEY,ready INT,heartbeat REAL);
            CREATE TABLE IF NOT EXISTS session_nonces(id TEXT PRIMARY KEY,expires REAL);
            ''')
    @contextlib.contextmanager
    def db(self,write=False):
        c=sqlite3.connect(self.root/'jobs.sqlite',timeout=20,isolation_level=None);c.row_factory=sqlite3.Row
        c.execute('PRAGMA foreign_keys=ON');c.execute('PRAGMA busy_timeout=20000')
        try:
            if write:c.execute('BEGIN IMMEDIATE')
            yield c
            if write:c.commit()
        except Problem:
            if write:c.commit()
            raise
        except BaseException:
            if write:c.rollback()
            raise
        finally:c.close()
    def account(self,owner):
        with self.db(True)as c:
            c.execute('INSERT OR IGNORE INTO accounts(owner,tier)VALUES(?,?)',(owner,'normal'))
            row=c.execute('SELECT * FROM accounts WHERE owner=?',(owner,)).fetchone()
        if not row['enabled']:raise Problem('FORBIDDEN')
        policies=self.settings.policies()
        if row['tier']not in policies:raise Problem('SERVICE_UNAVAILABLE')
        return row['tier'],policies[row['tier']]
    def set_tier(self,owner,tier):
        if tier not in self.settings.policies():raise ValueError('정의되지 않은 등급')
        with self.db(True)as c:c.execute('INSERT INTO accounts(owner,tier)VALUES(?,?)ON CONFLICT(owner)DO UPDATE SET tier=excluded.tier',(owner,tier))
    def health(self,ready):
        with self.db(True)as c:c.execute('INSERT INTO health VALUES(1,?,?)ON CONFLICT(singleton)DO UPDATE SET ready=excluded.ready,heartbeat=excluded.heartbeat',(int(ready),time.time()))
    def ready(self):
        with self.db()as c:row=c.execute('SELECT *FROM health WHERE singleton=1').fetchone()
        return row is not None and row['ready']and time.time()-row['heartbeat']<15
    def rate(self,owner,kind,limit):
        now=time.time()
        with self.db(True)as c:
            c.execute('DELETE FROM rates WHERE at<?',(now-60,))
            if c.execute('SELECT COUNT(*)FROM rates WHERE owner=?AND kind=?',(owner,kind)).fetchone()[0]>=limit:raise Problem('RATE_LIMITED',60)
            c.execute('INSERT INTO rates VALUES(?,?,?)',(owner,kind,now))
    def work(self,job):
        if str(uuid.UUID(job))!=job:raise ValueError('작업 ID 오류')
        return self.root/'work'/job
    def consume_nonce(self,key_id,nonce,now):
        key=hashlib.sha256((key_id+':'+nonce).encode()).hexdigest()
        with self.db(True)as c:
            c.execute('DELETE FROM session_nonces WHERE expires<?',(now,))
            if c.execute('SELECT 1 FROM session_nonces WHERE id=?',(key,)).fetchone():raise Problem('UNAUTHENTICATED')
            c.execute('INSERT INTO session_nonces VALUES(?,?)',(key,now+660))
    def touch_installation(self,owner,now):pass  # 로컬 시험용. 클라우드 저장소에만 TTL이 있다.
    def cleanup(self,job):
        path=self.work(job)
        if path.resolve().parent!=(self.root/'work').resolve():raise RuntimeError('작업 경로 불일치')
        if path.is_symlink():raise RuntimeError('작업 경로 링크 거절')
        if path.exists():shutil.rmtree(path)
    def result_path(self,job):self.work(job);return self.root/'results'/(job+'.musicxml')
    def _expire(self,c,row,now):
        if row['state']in TERMINAL and row['finished']is not None and now>=row['finished']+self.settings.result_seconds and row['state']!='expired':
            self.result_path(row['id']).unlink(missing_ok=True)
            c.execute("UPDATE jobs SET state='expired',updated=?,error=NULL,result_sha=NULL,result_bytes=NULL WHERE id=?",(now,row['id']))
            row=c.execute('SELECT * FROM jobs WHERE id=?',(row['id'],)).fetchone()
        return row
    def get(self,owner,job):
        with self.db(True)as c:
            row=c.execute('SELECT * FROM jobs WHERE owner=?AND id=?',(owner,job)).fetchone()
            if row is None:raise Problem('NOT_FOUND')
            if row['deleted']:raise Problem('RESULT_DELETED')
            if row['finished']and time.time()>=row['finished']+self.settings.metadata_seconds:
                self.result_path(job).unlink(missing_ok=True);c.execute('DELETE FROM jobs WHERE id=?',(job,));raise Problem('NOT_FOUND')
            return dict(self._expire(c,row,time.time()))
    def create(self,owner,key,options,image,policy):
        now=time.time();fp=hashlib.sha256(json.dumps(options,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        moved=None
        try:
            with self.db(True)as c:
                c.execute('DELETE FROM keys WHERE created<?',(now-self.settings.idempotency_seconds,))
                old=c.execute('SELECT *FROM keys WHERE owner=?AND key=?',(owner,key)).fetchone()
                if old:
                    if old['fingerprint']!=fp:raise Problem('IDEMPOTENCY_CONFLICT')
                    row=c.execute('SELECT *FROM jobs WHERE id=?',(old['job'],)).fetchone()
                    if row is None or row['deleted']:raise Problem('RESULT_DELETED')
                    row=self._expire(c,row,now)
                    if row['state']=='expired':raise Problem('RESULT_EXPIRED')
                    return dict(row),False
                manifest=self.settings.manifest()
                if options['engine_bundle_id']!=manifest['id']or manifest.get('accepting_new_jobs',True)is False:raise Problem('BUNDLE_NOT_AVAILABLE')
                active=c.execute("SELECT COUNT(*)FROM jobs WHERE owner=?AND state IN('queued','running','finalizing')AND deleted=0",(owner,)).fetchone()[0]
                if active>=policy['max_active_jobs']:raise Problem('ACTIVE_JOB_LIMIT',3)
                for span,maximum in ((3600,policy['jobs_per_hour']),(86400,policy['jobs_per_day'])):
                    if c.execute('SELECT COUNT(*)FROM jobs WHERE owner=?AND created>?',(owner,now-span)).fetchone()[0]>=maximum:raise Problem('QUOTA_EXCEEDED',span)
                job=str(uuid.uuid4());work=self.work(job);work.mkdir();moved=work
                # JPEG도 바이너리는 그대로 두며 원본 CLI가 시그니처로 읽도록 고정 파일명만 사용한다.
                os.replace(image,work/'input.png')
                c.execute('INSERT INTO jobs(id,owner,state,created,updated,input_sha,bundle,policy)VALUES(?,?,?,?,?,?,?,?)',
                          (job,owner,'queued',now,now,options['image_sha256'],json.dumps(self.settings.bundle()),json.dumps(policy)))
                c.execute('INSERT INTO keys VALUES(?,?,?,?,?)',(owner,key,fp,job,now))
                row=dict(c.execute('SELECT *FROM jobs WHERE id=?',(job,)).fetchone())
            return row,True
        except BaseException:
            if moved:self.cleanup(moved.name)
            raise
    def payload(self,row):
        from .progress import public_progress
        result=None
        if row['state']=='succeeded':result=dict(href='/v1/jobs/'+row['id']+'/result',media_type='application/vnd.recordare.musicxml+xml',
                  sha256=row['result_sha'],bytes=row['result_bytes'],expires_at=timestamp(row['finished']+self.settings.result_seconds))
        return dict(id=row['id'],status=row['state'],created_at=timestamp(row['created']),updated_at=timestamp(row['updated']),
                    input_sha256=row['input_sha'],engine_bundle=json.loads(row['bundle']),cancel_requested=bool(row['cancel']),
                    input_deleted_at=timestamp(row['input_deleted'])if row['input_deleted']else None,
                    poll_after_seconds=3 if row['state']in ACTIVE else None,result=result,error=json.loads(row['error'])if row['error']else None,
                    progress=public_progress(self.work(row['id']),row['state']))
    def cancel(self,owner,job):
        self.get(owner,job)
        with self.db(True)as c:
            row=c.execute('SELECT *FROM jobs WHERE id=?AND owner=?AND deleted=0',(job,owner)).fetchone()
            if row is None:raise Problem('NOT_FOUND')
            if row['state']=='cancelled':return dict(row),200
            if row['state']not in ('queued','running'):raise Problem('JOB_NOT_CANCELLABLE')
            c.execute('UPDATE jobs SET cancel=1,updated=?WHERE id=?',(time.time(),job));return dict(c.execute('SELECT *FROM jobs WHERE id=?',(job,)).fetchone()),202
    def delete(self,owner,job):
        with self.db(True)as c:
            row=c.execute('SELECT *FROM jobs WHERE id=?AND owner=?',(job,owner)).fetchone()
            if row is None:raise Problem('NOT_FOUND')
            if row['deleted']:return
            if row['state']not in TERMINAL:raise Problem('JOB_NOT_TERMINAL')
            self.result_path(job).unlink(missing_ok=True)
            c.execute("UPDATE jobs SET deleted=1,input_sha=?,bundle='{}',policy='{}',error=NULL,result_sha=NULL,result_bytes=NULL WHERE id=?",('0'*64,job))
    def claim(self):
        with self.db(True)as c:
            for row in c.execute("SELECT *FROM jobs WHERE state='queued'AND deleted=0 ORDER BY created").fetchall():
                if json.loads(row['bundle'])!=self.settings.bundle():continue
                # 관리된 계정 등급만 사용하며 token의 tier를 읽지 않는다.
                account=c.execute('SELECT *FROM accounts WHERE owner=?',(row['owner'],)).fetchone()
                policy=self.settings.policies()[account['tier']]
                count=c.execute("SELECT COUNT(*)FROM jobs WHERE owner=?AND state IN('running','finalizing')",(row['owner'],)).fetchone()[0]
                if count>=policy['max_running_jobs']:continue
                c.execute("UPDATE jobs SET state='running',updated=?WHERE id=?",(time.time(),row['id']))
                return dict(c.execute('SELECT *FROM jobs WHERE id=?',(row['id'],)).fetchone())
    def cancelled(self,job):
        with self.db()as c:return bool(c.execute('SELECT cancel FROM jobs WHERE id=?',(job,)).fetchone()[0])
    def pid(self,job,pid,created):
        with self.db(True)as c:c.execute('UPDATE jobs SET pid=?,pid_created=?WHERE id=?',(pid,created,job))
    def finalize(self,job,success,error=None):
        with self.db(True)as c:
            row=c.execute('SELECT *FROM jobs WHERE id=?',(job,)).fetchone();state='cancelled'if row['cancel']or error and error.code=='JOB_CANCELLED'else'succeeded'if success else'failed'
            c.execute("UPDATE jobs SET state='finalizing',updated=?WHERE id=?",(time.time(),job))
        self.cleanup(job) # 실패 시 finalizing 유지. 입력 삭제 확인 전에 완료라고 표시하지 않는다.
        now=time.time();result=self.result_path(job)
        if state!='succeeded':result.unlink(missing_ok=True)
        with self.db(True)as c:
            c.execute('UPDATE jobs SET state=?,finished=?,updated=?,input_deleted=?,pid=NULL,pid_created=NULL,error=?,result_sha=?,result_bytes=?WHERE id=?',
                      (state,now,now,now,json.dumps(error.payload(),ensure_ascii=False)if state=='failed'and error else None,
                       hashlib.sha256(result.read_bytes()).hexdigest()if state=='succeeded'else None,result.stat().st_size if state=='succeeded'else None,job))
    def recovery_rows(self):
        with self.db()as c:return [dict(r)for r in c.execute("SELECT *FROM jobs WHERE state IN('running','finalizing')")]
    def maintenance(self):
        now=time.time()
        with self.db(True)as c:
            c.execute('DELETE FROM keys WHERE created<?',(now-self.settings.idempotency_seconds,))
            for row in c.execute('SELECT *FROM jobs WHERE finished IS NOT NULL').fetchall():
                self._expire(c,row,now)
                if now>=row['finished']+self.settings.metadata_seconds or row['deleted']and now>=row['created']+self.settings.idempotency_seconds:
                    self.result_path(row['id']).unlink(missing_ok=True);c.execute('DELETE FROM jobs WHERE id=?',(row['id'],))
