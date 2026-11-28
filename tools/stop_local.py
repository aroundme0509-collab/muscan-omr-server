"""이 저장소에서 실행한 로컬 시험 프로세스만 확인 후 종료한다."""
import json
from pathlib import Path
import psutil
ROOT=Path(__file__).resolve().parents[1]

def main():
    record=ROOT/'.run/processes.json'
    if not record.exists():return
    for pid in json.loads(record.read_text(encoding='utf-8-sig')).values():
        try:
            p=psutil.Process(pid);args=p.cmdline()
            if Path(p.cwd()).resolve()!=ROOT.resolve()or not any(x in args for x in ('muscan_server.worker','uvicorn')):raise RuntimeError('프로세스 식별 불일치')
            children=p.children(recursive=True)
            for child in children:child.kill()
            p.kill();psutil.wait_procs(children+[p],timeout=10)
        except psutil.NoSuchProcess:pass
    record.unlink();print('로컬 시험 서버 종료 완료')
if __name__=='__main__':main()
