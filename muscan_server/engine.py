"""원본 엔진을 import하지 않는 별도 프로세스 실행기."""
import hashlib,json,os,subprocess,sys,time
from pathlib import Path
import psutil
from .errors import Problem
from .progress import ProgressObserver

def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

class ProcessNotStopped(RuntimeError):pass

def verify(settings):
    m=settings.manifest()
    for name,h in m['source_sha256'].items():
        if digest(settings.root/m.get('source_directory','vendor/homr')/name)!=h:raise RuntimeError('원본 소스 무결성 실패')
    for row in m['models']:
        if digest(settings.root/row['file'])!=row['sha256']or digest(settings.root/row['load_path'])!=row['sha256']:raise RuntimeError('모델 무결성 실패')
    return m

def terminate(pid,created):
    try:
        p=psutil.Process(pid)
        if abs(p.create_time()-created)>.01:raise ProcessNotStopped('프로세스 식별 불일치')
        processes=p.children(recursive=True)+[p]
        for proc in reversed(processes):
            try:proc.kill()
            except psutil.NoSuchProcess:pass
        _,alive=psutil.wait_procs(processes,timeout=10)
        if alive:raise ProcessNotStopped('프로세스 종료 미확인')
    except psutil.NoSuchProcess:pass
    except psutil.AccessDenied:raise ProcessNotStopped('프로세스 종료 권한 미확인')from None

class CliEngine:
    def __init__(self,settings):self.settings=settings;self.manifest=verify(settings)
    def run(self,work,limit,cancel,on_pid):
        verify(self.settings)
        env=os.environ.copy();env['PYTHONPATH']=str(self.settings.root/self.manifest.get('source_directory','vendor/homr'));env['PYTHONDONTWRITEBYTECODE']='1'
        env['OMP_NUM_THREADS']='4';env['OPENBLAS_NUM_THREADS']='4';env['CUDA_VISIBLE_DEVICES']=''
        env['PYTHONUNBUFFERED']='1'
        # PC 사전 검사 보조 방어. Docker 작업자는 network_mode:none으로 별도 강제한다.
        for key in ('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY'):env[key]='http://127.0.0.1:9'
        env['NO_PROXY']='';env['TMPDIR']=str(work);env['TEMP']=str(work);env['TMP']=str(work)
        command=[sys.executable,'-B','-m','homr.main',*self.manifest['cli_args'],str(work/'input.png')]
        options={'start_new_session':True}if os.name!='nt'else{'creationflags':subprocess.CREATE_NEW_PROCESS_GROUP}
        with (work/'private-engine.log').open('wb')as output:
            process=subprocess.Popen(command,cwd=work,env=env,stdout=output,stderr=subprocess.STDOUT,**options)
            created=None
            started=time.monotonic()
            try:
                created=psutil.Process(process.pid).create_time()
                on_pid(process.pid,created)
                progress=ProgressObserver(work)
                while process.poll()is None:
                    progress.poll()
                    if cancel():raise Problem('JOB_CANCELLED')
                    if time.monotonic()-started>limit:raise Problem('INFERENCE_TIMEOUT')
                    time.sleep(.1)
                if process.returncode:raise Problem('ENGINE_FAILED')
                progress.poll();progress.update('serializing',.94)
                result=work/'input.musicxml'
                if not result.exists():raise Problem('NO_SCORE')
                if result.stat().st_size>16777216:raise Problem('INVALID_ENGINE_OUTPUT')
                return result.read_bytes()
            finally:
                if process.poll()is None:
                    if created is not None:terminate(process.pid,created)
                    else:
                        try:process.kill()
                        except OSError:raise ProcessNotStopped('소유 프로세스 종료 미확인')from None
                try:process.wait(timeout=10)
                except subprocess.TimeoutExpired:raise ProcessNotStopped('프로세스 종료 대기 실패')from None
