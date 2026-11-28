"""설치·이미지 빌드 준비 전용. 서버 실행 코드에서는 호출하지 않는다."""
import hashlib,json,urllib.request,zipfile,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def main():
    manifest=json.loads((ROOT/'bundles'/os.getenv('MUSCAN_BUNDLE','480')/'manifest.json').read_bytes())
    for row in manifest['models']:
        target=ROOT/row['file'];target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists()and hashlib.sha256(target.read_bytes()).hexdigest()==row['sha256']:continue
        archive=target.with_suffix('.zip')
        try:
            urllib.request.urlretrieve(row['download'],archive)
            with zipfile.ZipFile(archive)as z:
                names=[n for n in z.namelist()if Path(n).name==target.name]
                if len(names)!=1:raise ValueError('배포 모델 이름 불일치')
                data=z.read(names[0])
                if hashlib.sha256(data).hexdigest()!=row['sha256']:raise ValueError('배포 모델 해시 불일치')
                target.write_bytes(data)
        finally:archive.unlink(missing_ok=True)
    print('고정 모델 복원 완료')
if __name__=='__main__':main()
