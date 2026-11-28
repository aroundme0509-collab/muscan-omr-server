"""실행 비밀·사용자 자료·모델 바이트를 제외한 서버 대응 소스를 준비한다."""
import tarfile,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def build():
    out=ROOT/'artifacts/server-source.tar.gz';out.parent.mkdir(exist_ok=True)
    with tarfile.open(out,'w:gz')as tar:
        for name in ('muscan_server','tools','vendor','schemas','contracts','tests'):
            if not(ROOT/name).exists():continue
            for p in (ROOT/name).rglob('*'):
                if p.is_file()and p.suffix not in ('.onnx','.pyc')and'__pycache__'not in p.parts:tar.add(p,arcname=p.relative_to(ROOT))
        manifests=[str(p.relative_to(ROOT)).replace('\\','/')for p in (ROOT/'bundles').glob('*/manifest.json')]
        for name in ('Dockerfile','compose.yaml','Caddyfile','requirements.lock','LICENSE','README.md','THIRD_PARTY.md','Start-Local.ps1','.gitignore','.gitattributes','.dockerignore','config/policies.json',*manifests):
            p=ROOT/name;tar.add(p,arcname=name)
    print('서버 대응 소스 묶음 생성 완료')
if __name__=='__main__':build()
