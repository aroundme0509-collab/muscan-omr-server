"""공식 Git 원본과 모델을 별도 서버에 배치한다. 원본 Python은 수정하지 않는다."""
import hashlib,json,os,shutil,subprocess,tarfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
COMMIT='5eed84636c96eca5ce6d8e2f62580b74e7ed85e8'

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def aliases(root):
    manifest=json.loads((root/'bundles'/os.getenv('MUSCAN_BUNDLE','480')/'manifest.json').read_bytes())
    for row in manifest['models']:
        source=root/row['file'];target=root/row['load_path'];target.parent.mkdir(parents=True,exist_ok=True)
        if not target.exists():
            try:os.link(source,target)
            except OSError:shutil.copyfile(source,target)
        if sha(source)!=row['sha256']or sha(target)!=row['sha256']:raise ValueError('가중치 해시 불일치')

def prepare(source,models):
    vendor=ROOT/'vendor/homr'
    if not vendor.exists():
        vendor.mkdir(parents=True)
        archive=ROOT/'.tmp/upstream.tar';archive.parent.mkdir(exist_ok=True)
        with archive.open('wb')as f:subprocess.run(['git','-C',str(source),'archive',COMMIT],stdout=f,check=True)
        with tarfile.open(archive)as tar:tar.extractall(vendor,filter='data')
        archive.unlink()
    names=subprocess.check_output(['git','-C',str(source),'ls-tree','-r','--name-only',COMMIT],text=True).splitlines()
    sources={}
    for name in names:
        p=vendor/name
        expected=subprocess.check_output(['git','-C',str(source),'show',COMMIT+':'+name])
        if p.read_bytes()!=expected:
            if p.read_bytes().replace(b'\r\n',b'\n')==expected.replace(b'\r\n',b'\n'):
                p.write_bytes(expected)
            else:raise ValueError('원본 변경: '+name)
        sources[name]=sha(p)
    dst=ROOT/'bundles/480/models';dst.mkdir(parents=True,exist_ok=True);rows=[]
    for name in ['encoder_pytorch_model_480-'+COMMIT+'.onnx','decoder_pytorch_model_480-'+COMMIT+'.onnx','segnet_308-3296ccd40960f90ca6ab9c035cca945675d30a0f.onnx']:
        target=dst/name
        if not target.exists():shutil.copyfile(models/name,target)
        if sha(target)!=sha(models/name):raise ValueError('복사 모델 불일치')
        if name.startswith('segnet'):load='vendor/homr/homr/segmentation/'+name
        else:load='vendor/homr/homr/transformer/'+name.replace('480-'+COMMIT,'465-597144cab54c8f6d0f6c9619df5c5312694eadd6')
        rows.append({'file':target.relative_to(ROOT).as_posix(),'load_path':load,'sha256':sha(target),'bytes':target.stat().st_size,
                     'download':'https://github.com/liebharc/homr/releases/download/onnx_checkpoints/'+name.replace('.onnx','.zip')})
    digest=hashlib.sha256(json.dumps({Path(r['file']).name:r['sha256']for r in rows},sort_keys=True,separators=(',',':')).encode()).hexdigest()
    manifest={'id':'480-cpu-fp32-v1','model_version':'480','code_revision':COMMIT,'artifacts_sha256':digest,
              'runtime_profile':'cpu-fp32-v1','serialization_profile':'musicxml-standard-v1','models':rows,'source_sha256':sources,
              'upstream':'https://github.com/liebharc/homr/tree/'+COMMIT,'cli_args':['--gpu','no','--no-title']}
    (ROOT/'bundles/480/manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    shutil.copyfile(vendor/'LICENSE',ROOT/'LICENSE')
    aliases(ROOT)
    print(json.dumps({'source_files':len(sources),'models':len(rows),'artifacts_sha256':digest},ensure_ascii=False))

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path);p.add_argument('--models',type=Path);p.add_argument('--aliases-only',action='store_true');a=p.parse_args()
    if a.aliases_only:aliases(ROOT)
    else:prepare(a.source,a.models)
