"""Cloud Run용 작업 상태/객체 저장. SQLite 및 엔진 내부 자료구조를 사용하지 않는다."""
import hashlib,json,os,time,uuid
from datetime import datetime,timezone
from google.cloud import firestore,storage,tasks_v2
from google.api_core.exceptions import AlreadyExists,NotFound
from google.protobuf import duration_pb2,timestamp_pb2
from .store import Store,ACTIVE,TERMINAL
from .errors import Problem
from .progress import public_progress

def digest(text):return hashlib.sha256(text.encode()).hexdigest()
def ttl(seconds):return datetime.fromtimestamp(seconds,timezone.utc)

class CloudStore:
    cloud=True
    work=Store.work
    cleanup=Store.cleanup
    def __init__(self,settings,db=None,bucket=None,queue=None):
        self.settings=settings;self.root=settings.data
        for n in('work','incoming','results','spool'):(self.root/n).mkdir(parents=True,exist_ok=True)
        self.project=os.environ['GOOGLE_CLOUD_PROJECT'];self.region=os.getenv('GOOGLE_CLOUD_REGION','asia-northeast3')
        self.db_client=db or firestore.Client(project=self.project)
        self.bucket=bucket or storage.Client(project=self.project).bucket(os.environ['MUSCAN_BUCKET'])
        self.queue=queue or tasks_v2.CloudTasksClient()
        self.worker_url=os.getenv('MUSCAN_WORKER_URL','').rstrip('/')
        self.caller=os.environ['MUSCAN_TASK_CALLER']
        self.parent=f'projects/{self.project}/locations/{self.region}/queues/'+os.getenv('MUSCAN_QUEUE','muscan-omr')
        self.namespace=os.getenv('MUSCAN_NAMESPACE','muscan')
    def ref(self,kind,key):return self.db_client.collection(self.namespace+'_'+kind).document(key)
    def txn(self,callback):return firestore.transactional(callback)(self.db_client.transaction())
    def account(self,owner):
        ref=self.ref('accounts',digest(owner));row=ref.get().to_dict()
        if row is None:
            try:ref.create({'tier':'normal','enabled':True})
            except AlreadyExists:pass
            row=ref.get().to_dict()
        if not row.get('enabled',True):raise Problem('FORBIDDEN')
        tier=row.get('tier','normal');policies=self.settings.policies()
        if tier not in policies:raise Problem('SERVICE_UNAVAILABLE')
        return tier,{**policies[tier],'max_active_jobs':3,'max_running_jobs':3,'max_active_songs':1,'max_parallel_pages_per_song':3}
    def ready(self):return bool(self.worker_url)
    def touch_installation(self,owner,now):
        self.ref('accounts',digest(owner)).set({'expiresAt':ttl(now+90*86400)},merge=True)
    def consume_nonce(self,key_id,nonce,now):
        ref=self.ref('rates','nonce-'+digest(key_id+':'+nonce))
        def update(t):
            old=ref.get(transaction=t).to_dict()
            if old and old.get('expiresAt') and old['expiresAt'].timestamp()>now:raise Problem('UNAUTHENTICATED')
            t.set(ref,{'expiresAt':ttl(now+660)})
        self.txn(update)
    def rate(self,owner,kind,limit):
        now=time.time();key=digest(owner+':'+kind+':'+str(int(now//60)));ref=self.ref('rates',key)
        def update(t):
            row=ref.get(transaction=t).to_dict()or{};count=row.get('count',0)
            if count>=limit:raise Problem('RATE_LIMITED',60)
            t.set(ref,{'count':count+1,'expiresAt':ttl(now+120)})
        self.txn(update)
    def blob(self,job,kind):self.work(job);return self.bucket.blob(f'{kind}/{job}'+('.musicxml'if kind=='results'else'.png'))
    def discard(self,job,kind):
        try:self.blob(job,kind).delete()
        except NotFound:pass
    def row(self,job):
        self.work(job);row=self.ref('jobs',job).get().to_dict()
        if row is None:raise Problem('NOT_FOUND')
        return row
    def get(self,owner,job):
        row=self.row(job)
        if row['owner']!=owner:raise Problem('NOT_FOUND')
        if row['deleted']:raise Problem('RESULT_DELETED')
        now=time.time()
        if row['state']in TERMINAL and row.get('finished'):
            if now>=row['finished']+self.settings.metadata_seconds:raise Problem('NOT_FOUND')
            if row['state']!='expired'and now>=row['finished']+self.settings.result_seconds:
                self.expire(job);row=self.row(job)
        return row
    def dispatch(self,job,operation='run',delay=0,tag=''):
        if not self.worker_url:raise Problem('SERVICE_UNAVAILABLE',3)
        task={'name':self.parent+'/tasks/'+job+('-'+operation+('-'+tag if tag else'')if operation!='run'else''),
              'http_request':{'http_method':tasks_v2.HttpMethod.POST,'url':self.worker_url+'/task',
                 'headers':{'Content-Type':'application/json'},'body':json.dumps({'job':job,'operation':operation,'lease':tag}).encode(),
                 'oidc_token':{'service_account_email':self.caller,'audience':self.worker_url}},
              'dispatch_deadline':duration_pb2.Duration(seconds=1200)}
        if delay:
            stamp=timestamp_pb2.Timestamp();stamp.FromDatetime(ttl(time.time()+delay));task['schedule_time']=stamp
        try:self.queue.create_task(request={'parent':self.parent,'task':task})
        except AlreadyExists:pass
    def create(self,owner,key,options,image,policy):
        now=time.time();job=str(uuid.uuid4());fp=digest(json.dumps(options,sort_keys=True,separators=(',',':')))
        keyref=self.ref('keys',digest(owner+':'+key));ownerref=self.ref('owners',digest(owner))
        selected=self.settings.select_bundle(options['engine_bundle_id'])
        if not selected.manifest().get('accepting_new_jobs',True):raise Problem('BUNDLE_NOT_AVAILABLE')
        # 외부 부작용은 트랜잭션 콜백 밖에서 수행한다. 중복 객체는 후속 정리한다.
        self.blob(job,'inputs').upload_from_filename(str(image),content_type='application/octet-stream',if_generation_match=0)
        newref=self.ref('jobs',job)
        def reserve(t):
            old=keyref.get(transaction=t).to_dict()
            if old and now-old['created']<self.settings.idempotency_seconds:
                if old['fingerprint']!=fp:raise Problem('IDEMPOTENCY_CONFLICT')
                previous=self.ref('jobs',old['job']).get(transaction=t).to_dict()
                if not previous or previous['deleted']:raise Problem('RESULT_DELETED')
                if previous['state']=='expired':raise Problem('RESULT_EXPIRED')
                return previous,False
            account=ownerref.get(transaction=t).to_dict()or{}
            from .page_admission import admitted
            ids=set(account.get('active_jobs',[]))
            if account.get('active'):ids.add(account['active'])
            if len(ids)>4:raise Problem('SERVICE_UNAVAILABLE',3)
            active=admitted([self.ref('jobs',i).get(transaction=t).to_dict()for i in sorted(ids)],options.get('client_song_id'))
            history=[v for v in account.get('history',[])if now-v<86400]
            hc=sum(now-v<3600 for v in history);dc=len(history)
            if hc>=policy['jobs_per_hour']or dc>=policy['jobs_per_day']:raise Problem('QUOTA_EXCEEDED',60)
            row={'id':job,'owner':owner,'state':'queued','created':now,'updated':now,'finished':None,'input_sha':options['image_sha256'],
                 'bundle':json.dumps(selected.bundle()),'policy':json.dumps(policy),'cancel':False,'deleted':False,'error':None,'client_song_id':options.get('client_song_id'),
                 'input_deleted':None,'result_sha':None,'result_bytes':None,'lease':None,'lease_until':None,'expiresAt':ttl(now+self.settings.metadata_seconds+1800)}
            t.set(newref,row);t.set(keyref,{'job':job,'fingerprint':fp,'created':now,'expiresAt':ttl(now+self.settings.idempotency_seconds)})
            t.set(ownerref,{'active':job,'active_jobs':active+[job],'history':history+[now],'expiresAt':ttl(now+90*86400)})
            return row,True
        registered=False
        try:
            row,new=self.txn(reserve);registered=new
            if not new:self.discard(job,'inputs')
            if row['state']=='queued':self.dispatch(row['id'])
            return row,new
        except Exception:
            if not registered:self.discard(job,'inputs')
            # 등록 후 전송 실패는 queued 상태로 보존한다. 같은 키의 재시도가 안전하게 재전송한다.
            raise
    def payload(self,row):
        result=Store.payload(self,row)
        if row['state']=='running':result['progress']=row.get('progress')or result['progress']
        return result
    def result_path(self,job):
        self.work(job);path=self.root/'results'/(job+'.musicxml')
        self.blob(job,'results').download_to_filename(str(path));return path
    def cancel(self,owner,job):
        self.get(owner,job);ref=self.ref('jobs',job)
        def update(t):
            row=ref.get(transaction=t).to_dict()
            if row['state']=='cancelled':return row,200
            if row['state']not in('queued','running'):raise Problem('JOB_NOT_CANCELLABLE')
            row.update(cancel=True,updated=time.time());t.update(ref,{'cancel':True,'updated':row['updated']});return row,202
        row,status=self.txn(update)
        if row['state']=='queued':self.finish(job,None,Problem('JOB_CANCELLED'));return self.get(owner,job),200
        return row,status
    def delete(self,owner,job):
        row=self.get(owner,job)
        if row['state']not in TERMINAL:raise Problem('JOB_NOT_TERMINAL')
        self.discard(job,'results');self.ref('jobs',job).update({'deleted':True,'result_sha':None,'result_bytes':None,'error':None})
    def claim(self,job):
        ref=self.ref('jobs',job);now=time.time();lease=uuid.uuid4().hex
        def update(t):
            row=ref.get(transaction=t).to_dict()
            if not row or row['state']not in ACTIVE:return None
            self.settings.select_bundle(json.loads(row['bundle']))
            if row['state']!='queued':return None
            row.update(state='running',updated=now,lease=lease,lease_until=now+json.loads(row['policy'])['max_run_seconds']+120)
            t.update(ref,{k:row[k]for k in('state','updated','lease','lease_until')});return row
        return self.txn(update)
    def update_progress(self,job,lease,work):
        row=self.row(job)
        if row.get('lease')!=lease or row['state']!='running':return True
        progress=public_progress(work,'running')
        if row.get('progress')!=progress:self.ref('jobs',job).update({'progress':progress,'updated':time.time()})
        return row['cancel']
    def finish(self,job,lease,error=None,raw=None):
        row=self.row(job)
        if row['state']not in ACTIVE:return
        if lease is not None and row.get('lease')!=lease:return
        final='cancelled'if row['cancel']or error and error.code=='JOB_CANCELLED'else'failed'if error else'succeeded'
        if final=='succeeded'and raw is None:raise ValueError('결과 없음')
        # 먼저 잠근 상태로 바꾼 뒤 삭제를 확인한다. 실패하면 terminal로 표시하지 않는다.
        ref=self.ref('jobs',job)
        def finalizing(t):
            current=ref.get(transaction=t).to_dict()
            if current['state']not in ACTIVE or current.get('lease')!=row.get('lease'):return False
            t.update(ref,{'state':'finalizing','updated':time.time()});return True
        if not self.txn(finalizing):return
        self.cleanup(job);self.discard(job,'inputs')
        if final=='succeeded':self.blob(job,'results').upload_from_string(raw,content_type='application/vnd.recordare.musicxml+xml')
        else:self.discard(job,'results')
        now=time.time();ownerref=self.ref('owners',digest(row['owner']))
        def terminal(t):
            current=ref.get(transaction=t).to_dict();owner=ownerref.get(transaction=t).to_dict()or{}
            if current['state']!='finalizing'or current.get('lease')!=row.get('lease'):return
            t.update(ref,{'state':final,'finished':now,'updated':now,'input_deleted':now,'error':json.dumps(error.payload(),ensure_ascii=False)if final=='failed'and error else None,
                          'result_sha':hashlib.sha256(raw).hexdigest()if final=='succeeded'else None,'result_bytes':len(raw)if final=='succeeded'else None,'expiresAt':ttl(now+self.settings.metadata_seconds)})
            if owner.get('active')==job:t.update(ownerref,{'active':None})
        self.txn(terminal)
        # 24시간 만료는 앱 접속 여부와 무관하게 예약한다. 작업 전송 실패 시 HTTP 재시도로 다시 시도한다.
        self.dispatch(job,'expire',self.settings.result_seconds+1)
    def expire(self,job):
        row=self.row(job)
        if row['state']not in TERMINAL or not row.get('finished'):return
        if time.time()<row['finished']+self.settings.result_seconds:return
        self.discard(job,'results');self.ref('jobs',job).update({'state':'expired','updated':time.time(),'error':None,'result_sha':None,'result_bytes':None})
