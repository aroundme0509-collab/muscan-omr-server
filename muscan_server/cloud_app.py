"""Cloud Run API/비공개 작업자. 원본 homr는 CLI 프로세스로만 실행한다."""
import json,os,threading,time,uuid
from fastapi import FastAPI,Request
from starlette.responses import JSONResponse
from .config import Settings
from .cloud_store import CloudStore
from .api import create_app as create_api,problem_response
from .errors import Problem
from .engine import CliEngine,verify
from .xml_boundary import XmlBoundary
from .store import ACTIVE,TERMINAL
from .worker_capacity import capacity,Telemetry

def create_app():
    settings=Settings.environment();store=CloudStore(settings)
    if os.getenv('MUSCAN_ROLE')!='worker':
        app=create_api(settings,store)
        @app.get('/healthz')
        async def health():return {'ready':True,'role':'api','bundle':settings.manifest()['id']}
        return app
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    # 이 경로는 Cloud Run IAM으로 task-caller 계정에 한정한다.
    parallelism=capacity()
    engines={s.manifest()['id']:CliEngine(s)for s in settings.approved()}
    boundary=XmlBoundary(settings.root);slot=threading.BoundedSemaphore(parallelism)
    telemetry=Telemetry(parallelism)
    @app.get('/healthz')
    def health():return {'ready':True,'role':'worker','bundle':settings.manifest()['id'],'parallelism':parallelism}
    @app.post('/task')
    def task(data:dict,request:Request):
        job=data.get('job','');operation=data.get('operation','run')
        try:
            if str(uuid.UUID(job))!=job:raise ValueError()
        except(ValueError,TypeError):return JSONResponse({'error':'invalid_job'},status_code=400)
        # 인증은 비공개 서비스의 Cloud Run IAM이 검증한다. 헤더는 추가 형식 검사다.
        if not request.headers.get('x-cloudtasks-taskname'):return JSONResponse({'error':'task_required'},status_code=403)
        try:row=store.row(job)
        except Problem as e:
            if e.code=='NOT_FOUND':return {'ignored':True}
            raise
        if operation=='expire':store.expire(job);return {'expired':True}
        if operation=='watchdog':
            if row['state']in ACTIVE and row.get('lease')==data.get('lease'):
                if time.time()<row.get('lease_until',0):return JSONResponse({'retry':True},status_code=503)
                store.finish(job,row['lease'],Problem('SERVICE_RESTARTED'))
            return {'checked':True}
        if operation!='run':return JSONResponse({'error':'operation'},status_code=400)
        if row['state']in TERMINAL:
            if row['state']!='expired'and row.get('finished'):store.dispatch(job,'expire',max(0,row['finished']+settings.result_seconds+1-time.time()))
            return {'already_finished':True}
        if not slot.acquire(blocking=False):return JSONResponse({'retry':True},status_code=503)
        measurement=None;outcome='unclaimed'
        try:
            row=store.claim(job)
            if row is None:return {'already_claimed':True}
            measurement=telemetry.start(job,row['created'],json.loads(row['bundle'])['id'])
            lease=row['lease'];policy=json.loads(row['policy']);work=store.work(job)
            try:
                # 정상 콜백이 사라져도 무한 running/입력 보관이 되지 않게 별도 감시 작업을 예약한다.
                store.dispatch(job,'watchdog',max(1,row['lease_until']-time.time()+1),lease)
                if row['cancel']:raise Problem('JOB_CANCELLED')
                if time.time()-row['created']>policy['max_queue_seconds']:raise Problem('QUEUE_TIMEOUT')
                work.mkdir(parents=True,exist_ok=True)
                store.blob(job,'inputs').download_to_filename(str(work/'input.png'))
                last=[0.,False]
                def cancelled():
                    if time.monotonic()-last[0]>=1:
                        last[:]=[time.monotonic(),store.update_progress(job,lease,work)]
                    return last[1]
                engine=engines[json.loads(row['bundle'])['id']]
                raw=engine.run(work,policy['max_run_seconds'],cancelled,lambda pid,created:None)
                output=boundary.sanitize(raw,policy['max_result_bytes'])
                store.finish(job,lease,raw=output)
                outcome='succeeded'
                return {'finished':True}
            except Problem as e:
                outcome=e.code
                store.finish(job,lease,e);return {'finished':True,'code':e.code}
            except Exception:
                outcome='ENGINE_FAILED'
                # 부작용 로그에 원본/엔진 내용을 내보내지 않는다. 정리 실패는 task 재전달과 감시 작업이 처리한다.
                try:store.finish(job,lease,Problem('ENGINE_FAILED'))
                except Exception:return JSONResponse({'retry':True},status_code=503)
                return {'finished':True,'code':'ENGINE_FAILED'}
        finally:
            try:
                if measurement:measurement.finish(outcome)
            finally:slot.release()
    return app
