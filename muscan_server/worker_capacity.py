"""한 인스턴스의 제한된 OMR 병렬 실행과 사용자 내용 없는 성능 기록."""
import json,os,threading,time
from pathlib import Path

def capacity():
    value=int(os.getenv('MUSCAN_CLOUD_WORKER_SLOTS','1'))
    if not 1<=value<=2:raise ValueError('작업자 병렬도는 1 또는 2여야 합니다.')
    return value

def memory_bytes():
    for path in ('/sys/fs/cgroup/memory.current','/sys/fs/cgroup/memory/memory.usage_in_bytes'):
        try:return int(Path(path).read_text().strip())
        except (OSError,ValueError):pass
    return None

class Telemetry:
    def __init__(self,slots):self.slots=slots;self.lock=threading.Lock();self.active=0
    def start(self,job,created,bundle=None):
        with self.lock:self.active+=1;active=self.active
        print(json.dumps({'event':'muscan_omr_start','job_id':job,'bundle':bundle,'parallelism':self.slots,'active':active,'queue_seconds':round(max(0,time.time()-created),3),'instance_memory_bytes':memory_bytes()}),flush=True)
        return Measurement(self,job)

class Measurement:
    def __init__(self,parent,job):
        self.parent=parent;self.job=job;self.start=time.monotonic();self.peak=memory_bytes();self.stop=threading.Event()
        self.thread=threading.Thread(target=self.sample,daemon=True);self.thread.start()
    def sample(self):
        while not self.stop.wait(1):
            value=memory_bytes()
            if value is not None:self.peak=max(self.peak or 0,value)
    def finish(self,outcome):
        self.stop.set();self.thread.join(timeout=2)
        value=memory_bytes()
        if value is not None:self.peak=max(self.peak or 0,value)
        with self.parent.lock:self.parent.active-=1;active=self.parent.active
        print(json.dumps({'event':'muscan_omr_finish','job_id':self.job,'parallelism':self.parent.slots,'active_after':active,'outcome':outcome,'elapsed_seconds':round(time.monotonic()-self.start,3),'instance_memory_peak_bytes':self.peak}),flush=True)
