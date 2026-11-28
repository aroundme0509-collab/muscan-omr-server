"""원본 CLI의 기존 출력에서 공개 작업 진행 집계만 만든다."""
import json,re,math

STAGES={'queued','initializing','detecting','recognizing','serializing','finalizing','complete'}

class ProgressObserver:
    def __init__(self,work):
        self.work=work;self.offset=0;self.pending=b'';self.total=0;self.done=0;self.fraction=0;self.previous=None
        self.update('initializing',.03)
    def update(self,stage,fraction):
        self.fraction=max(self.fraction,min(.94,float(fraction)))
        data={'version':1,'stage':stage,'fraction':self.fraction,'completed_units':self.done,'total_units':self.total or None}
        if data==self.previous:return
        path=self.work/'progress.json';temporary=self.work/'progress.tmp'
        temporary.write_text(json.dumps(data,separators=(',',':')),encoding='utf-8');temporary.replace(path);self.previous=data
    def feed(self,line):
        if 'Starting Inference.'in line:self.update('detecting',.08)
        match=re.search(r'Found\s+(\d+)\s+connected staffs',line)
        if match:
            # 연결된 피아노 시스템 한 개에 오른손/왼손 추론이 각각 진행된다.
            units=re.search(r':\s*\[([\d,\s]+)\]',line)
            count=sum(map(int,re.findall(r'\d+',units[1])))if units else int(match[1])
            self.total=max(1,min(1000,count));self.update('recognizing',.22)
        if 'Inference Time Tromr:'in line and self.total:
            self.done=min(self.total,self.done+1);self.update('recognizing',.22+.68*self.done/self.total)
    def poll(self):
        path=self.work/'private-engine.log'
        if not path.exists():return
        with path.open('rb')as f:
            f.seek(self.offset);chunk=f.read(131072);self.offset=f.tell()
        lines=(self.pending+chunk).split(b'\n');self.pending=lines.pop()[-8192:]
        for line in lines:self.feed(line[:8192].decode('utf-8',errors='replace'))

def public_progress(work,state):
    fallback={'queued':('queued',0),'running':('initializing',.03),'finalizing':('finalizing',.97),'succeeded':('complete',1)}
    if state not in fallback:return None
    stage,fraction=fallback[state]
    result={'version':1,'stage':stage,'fraction':fraction,'completed_units':0,'total_units':None}
    if state!='running':return result
    try:
        path=work/'progress.json'
        if path.stat().st_size>2048:return result
        raw=json.loads(path.read_bytes());value=raw.get('fraction');done=raw.get('completed_units');total=raw.get('total_units')
        if raw.get('stage')not in STAGES or isinstance(value,bool)or not isinstance(value,(int,float))or not math.isfinite(value)or not 0<=value<=.94:return result
        if isinstance(done,bool)or not isinstance(done,int)or not 0<=done<=1000:return result
        if total is not None and(isinstance(total,bool)or not isinstance(total,int)or not 1<=total<=1000 or done>total):return result
        return {'version':1,'stage':raw['stage'],'fraction':value,'completed_units':done,'total_units':total}
    except (OSError,ValueError,TypeError):return result
