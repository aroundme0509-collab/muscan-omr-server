"""실제 HTTPS API와 별도 작업자를 통해 기존 샘플 한 장을 변환한다."""
import hashlib,json,ssl,sys,time,uuid
from pathlib import Path
import httpx,jwt
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from muscan_server.config import Settings

def main(container=False):
    s=Settings.environment();now=int(time.time())
    token=jwt.encode(dict(sub='local-reviewer',iss=s.issuer,aud=s.audience,exp=now+900,scope='omr:read omr:write'),(ROOT/'.run/private.pem').read_bytes(),algorithm='RS256')
    image=ROOT.parent.parent/'480/inputs/sample-FaurReveSample/page-1.png'
    data=image.read_bytes();headers={'Authorization':'Bearer '+token,'Idempotency-Key':str(uuid.uuid4())}
    options={'engine_bundle_id':s.bundle()['id'],'image_sha256':hashlib.sha256(data).hexdigest(),'purpose':'page'}
    context=ssl.create_default_context(cafile=str(ROOT/'.run/tls-cert.pem'))
    out=ROOT.parent/'phase3/https';out.mkdir(exist_ok=True)
    with httpx.Client(base_url='https://localhost:8443',verify=context,trust_env=False,timeout=60)as c:
        for _ in range(60):
            try:
                r=c.get('/v1/capabilities',headers=headers)
                if r.status_code==200:break
            except httpx.TransportError:pass
            time.sleep(1)
        else:raise RuntimeError('HTTPS 서버 시작 확인 실패')
        started=time.perf_counter()
        r=c.post('/v1/jobs',headers=headers,files={'image':('page.png',data,'image/png'),'options':(None,json.dumps(options),'application/json')})
        if r.status_code==503:
            time.sleep(3);r=c.post('/v1/jobs',headers=headers,files={'image':('page.png',data,'image/png'),'options':(None,json.dumps(options),'application/json')})
        assert r.status_code==202,r.text
        job=r.json()['id'];same=c.post('/v1/jobs',headers=headers,files={'image':('page.png',data,'image/png'),'options':(None,json.dumps(options),'application/json')})
        assert same.json()['id']==job
        for _ in range(300):
            r=c.get('/v1/jobs/'+job,headers=headers);r.raise_for_status();status=r.json()
            if status['status']in ('succeeded','failed','cancelled'):break
            time.sleep(1)
        assert status['status']=='succeeded',status
        result=c.get('/v1/jobs/'+job+'/result',headers=headers);result.raise_for_status()
        assert status['input_deleted_at']is not None
        assert hashlib.sha256(result.content).hexdigest()==status['result']['sha256']
        assert not(s.data/'work'/job).exists()
        (out/'result.musicxml').write_bytes(result.content)
        legal=c.get('/legal/source.tar.gz');assert legal.status_code==200
        assert c.get('/v1/capabilities').status_code==401
        other=jwt.encode(dict(sub='another-reviewer',iss=s.issuer,aud=s.audience,exp=now+900,scope='omr:read omr:write'),(ROOT/'.run/private.pem').read_bytes(),algorithm='RS256')
        assert c.get('/v1/jobs/'+job+'/result',headers={'Authorization':'Bearer '+other}).status_code==404
        # 실 CLI 프로세스도 취소 시 끝나고 원본 입력이 정리되는지 확인한다.
        headers['Idempotency-Key']=str(uuid.uuid4())
        created=c.post('/v1/jobs',headers=headers,files={'image':('page.png',data,'image/png'),'options':(None,json.dumps(options),'application/json')})
        assert created.status_code==202;cancel_id=created.json()['id']
        for _ in range(100):
            state=c.get('/v1/jobs/'+cancel_id,headers=headers).json()
            if state['status']=='running':break
            time.sleep(.1)
        assert c.post('/v1/jobs/'+cancel_id+'/cancel',headers=headers).status_code==202
        for _ in range(100):
            state=c.get('/v1/jobs/'+cancel_id,headers=headers).json()
            if state['status']=='cancelled':break
            time.sleep(.1)
        assert state['status']=='cancelled'and state['input_deleted_at']and not(s.data/'work'/cancel_id).exists()
        if container:
            import subprocess
            docker='C:/Users/USER/AppData/Local/Programs/DockerDesktop/resources/bin/docker.exe'
            code="import sys;from muscan_server.config import Settings;from muscan_server.store import Store;s=Store(Settings.environment());assert all(not s.work(j).exists() for j in sys.argv[1:]);c=s.db();db=c.__enter__();assert all(db.execute('SELECT input_deleted IS NOT NULL AND pid IS NULL FROM jobs WHERE id=?',(j,)).fetchone()[0] for j in sys.argv[1:]);print('컨테이너 내부 입력 삭제 확인')"
            subprocess.run([docker,'compose','exec','-T','worker','python','-c',code,job,cancel_id],cwd=ROOT,check=True)
        proof=dict(passed=True,https_certificate_verified=True,seconds=time.perf_counter()-started,job=job,
                   duplicate_reused=True,input_removed=True,xml_sha256=status['result']['sha256'],bytes=len(result.content),
                   state=status,source_archive_available=True,unauthenticated_rejected=True,other_user_rejected=True,
                   real_cli_cancelled_and_cleaned=True)
        proof['container_volume_cleanup_verified']=container
        (out/'result.json').write_text(json.dumps(proof,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({k:proof[k]for k in ('passed','seconds','duplicate_reused','input_removed','bytes')},ensure_ascii=False))
if __name__=='__main__':main('--container'in sys.argv)
