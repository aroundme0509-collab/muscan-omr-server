import json,os,re
from dataclasses import dataclass,replace
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

@dataclass
class Settings:
    root: Path=ROOT
    data: Path=ROOT/'.run/data'
    public_key: Path=ROOT/'.run/public.pem'
    issuer: str='https://localhost:8443/local-issuer'
    audience: str='muscan-omr'
    result_seconds: int=86400
    metadata_seconds: int=604800
    idempotency_seconds: int=86400
    worker_slots: int=2
    bundle_name: str="480"

    @classmethod
    def environment(cls):
        root=Path(os.getenv('MUSCAN_ROOT',str(ROOT))).resolve()
        return cls(root=root,data=Path(os.getenv('MUSCAN_DATA',str(root/'.run/data'))).resolve(),
                   public_key=Path(os.getenv('MUSCAN_PUBLIC_KEY',str(root/'.run/public.pem'))).resolve(),
                   issuer=os.getenv('MUSCAN_ISSUER','https://localhost:8443/local-issuer'),
                   audience=os.getenv('MUSCAN_AUDIENCE','muscan-omr'),
                   worker_slots=int(os.getenv('MUSCAN_WORKER_SLOTS','2')),bundle_name=os.getenv('MUSCAN_BUNDLE','480'))

    def policies(self):return json.loads((self.root/'config/policies.json').read_bytes())

    def manifest(self):
        if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,63}',self.bundle_name):raise ValueError('모델 묶음 이름 오류')
        return json.loads((self.root/'bundles'/self.bundle_name/'manifest.json').read_bytes())

    def bundle(self):
        m=self.manifest()
        return {k:m[k]for k in ('id','model_version','code_revision','artifacts_sha256','runtime_profile','serialization_profile')}

    def approved(self):
        names=list(dict.fromkeys([self.bundle_name,*filter(None,os.getenv('MUSCAN_COMPAT_BUNDLES','').split(','))]))
        return [replace(self,bundle_name=name)for name in names]

    def select_bundle(self,identity):
        from .errors import Problem
        for candidate in self.approved():
            bundle=candidate.bundle()
            if (bundle==identity if isinstance(identity,dict)else bundle['id']==identity):return candidate
        raise Problem('BUNDLE_NOT_AVAILABLE')
