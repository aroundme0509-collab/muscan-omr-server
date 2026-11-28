import concurrent.futures,json,os,time
from pathlib import Path
from .config import Settings
from .store import Store
from .engine import CliEngine,terminate,ProcessNotStopped
from .errors import Problem
from .xml_boundary import XmlBoundary
from .locks import FileLock as WorkerLock

class Worker:
    def __init__(self,settings,engine=None):
        self.settings=settings;self.store=Store(settings);self.engine=engine or CliEngine(settings);self.boundary=XmlBoundary(settings.root)
    def recover(self):
        for row in self.store.recovery_rows():
            if row['pid']is not None:terminate(row['pid'],row['pid_created'])
            else:
                # spawn 직후 PID 기록 전에 중단된 창도 작업 이미지의 정확한 경로로 확인한다.
                import psutil
                target=str(self.store.work(row['id'])/'input.png')
                for p in psutil.process_iter(['pid','create_time','cmdline']):
                    args=p.info['cmdline']or[]
                    if 'homr.main'in args and target in args:terminate(p.pid,p.info['create_time'])
            self.store.finalize(row['id'],False,Problem('SERVICE_RESTARTED'))
        with self.store.db(True)as c:
            known={r[0]for r in c.execute('SELECT id FROM jobs')}
            for p in (self.store.root/'work').iterdir():
                if p.name not in known:self.store.cleanup(p.name)
        # 앱이 수락한 적 없는 임시 업로드는 단독 API 시작 시 별도 정리한다.
    def process(self,row):
        job=row['id'];policy=json.loads(row['policy']);work=self.store.work(job)
        try:
            if json.loads(row['bundle'])!=self.settings.bundle():raise Problem('SERVICE_UNAVAILABLE')
            if row['cancel']:raise Problem('JOB_CANCELLED')
            if time.time()-row['created']>policy['max_queue_seconds']:raise Problem('QUEUE_TIMEOUT')
            raw=self.engine.run(work,policy['max_run_seconds'],lambda:self.store.cancelled(job),lambda pid,created:self.store.pid(job,pid,created))
            output=self.boundary.sanitize(raw,policy['max_result_bytes'])
            target=self.store.result_path(job);temp=target.with_suffix('.tmp');temp.write_bytes(output);os.replace(temp,target)
            self.store.finalize(job,True)
        except ProcessNotStopped:
            with self.store.db(True)as c:c.execute("UPDATE jobs SET state='finalizing',updated=?WHERE id=?",(time.time(),job))
            self.store.health(False)
            raise
        except Problem as error:self.store.finalize(job,False,error)
        except Exception:
            # 삭제 실패도 정상 종료로 덮지 않는다. finalizing이면 운영 점검 대상으로 유지한다.
            with self.store.db()as c:current=c.execute('SELECT state FROM jobs WHERE id=?',(job,)).fetchone()[0]
            if current=='finalizing':raise
            self.store.finalize(job,False,Problem('ENGINE_FAILED'))
    def once(self):
        row=self.store.claim()
        if row:self.process(row)
        return bool(row)
    def serve(self):
        with WorkerLock(self.settings.data):
            self.store.health(False)
            try:
                self.recover()
                with concurrent.futures.ThreadPoolExecutor(max_workers=self.settings.worker_slots)as pool:
                    active=set()
                    try:
                        while True:
                            done={f for f in active if f.done()}
                            for f in done:f.result()
                            active-=done;self.store.maintenance();self.store.health(True)
                            if len(active)<self.settings.worker_slots:
                                row=self.store.claim()
                                if row:active.add(pool.submit(self.process,row))
                            time.sleep(.2)
                    except BaseException:
                        self.store.health(False)
                        raise
            finally:self.store.health(False)

if __name__=='__main__':Worker(Settings.environment()).serve()
