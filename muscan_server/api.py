import base64,hashlib,json,re,uuid,tempfile,os
from contextlib import asynccontextmanager
from pathlib import Path
import jwt,yaml
from fastapi import FastAPI,Request
from fastapi.exceptions import RequestValidationError
from starlette.datastructures import UploadFile
from starlette.responses import JSONResponse,Response,FileResponse,HTMLResponse
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartException
from PIL import Image,UnidentifiedImageError
from .config import Settings
from .errors import Problem
from .store import Store,ACTIVE
from .locks import FileLock

def problem_response(exc):
    headers={'Cache-Control':'no-store'}
    if exc.status==401:headers['WWW-Authenticate']='Bearer realm="omr"'
    if exc.retry_after:headers['Retry-After']=str(exc.retry_after)
    return JSONResponse(exc.payload(),status_code=exc.status,media_type='application/problem+json',headers=headers)

def identity(headers,settings,scope):
    try:
        value=headers.get('authorization','')
        if not value.startswith('Bearer ')or len(value)>16384:raise ValueError()
        from .install_session import KEY_ID
        kid=jwt.get_unverified_header(value[7:]).get('kid')
        if kid is None:key=settings.public_key
        elif kid==KEY_ID and os.getenv('MUSCAN_SESSION_PUBLIC_KEY'):key=Path(os.environ['MUSCAN_SESSION_PUBLIC_KEY'])
        else:raise ValueError()
        payload=jwt.decode(value[7:],key.read_bytes(),algorithms=['RS256'],issuer=settings.issuer,
                           audience=settings.audience,options={'require':['exp','iss','aud','sub']})
        if not isinstance(payload['sub'],str)or not 0<len(payload['sub'])<=200:raise ValueError()
        if not isinstance(payload.get('scope'),str):raise ValueError()
    except (jwt.PyJWTError,ValueError,OSError):raise Problem('UNAUTHENTICATED')from None
    if scope not in payload['scope'].split():raise Problem('FORBIDDEN')
    return payload['sub']

class Guard:
    """본문 버퍼링보다 먼저 인증·용량 상한을 검사하는 ASGI 경계."""
    def __init__(self,app,settings,store):self.app=app;self.settings=settings;self.store=store
    async def __call__(self,scope,receive,send):
        if scope['type']!='http' or not scope['path'].startswith('/v1/'):
            return await self.app(scope,receive,send)
        from starlette.datastructures import Headers
        try:
            if scope.get('scheme')!='https':raise Problem('INVALID_REQUEST')
            headers=Headers(scope=scope);method=scope['method']
            from .install_session import PATH
            if scope['path']==PATH and method=='POST':
                policy={'max_request_bytes':8192}
            else:
                owner=identity(headers,self.settings,'omr:read'if method=='GET'else'omr:write')
                tier,policy=self.store.account(owner);create=method=='POST'and scope['path']=='/v1/jobs'
                self.store.rate(owner,'create'if create else'read',policy['create_requests_per_minute'if create else'read_requests_per_minute'])
                scope.setdefault('state',{}).update(owner=owner,policy=policy,tier=tier)
            length=headers.get('content-length')
            if length is not None:
                try:n=int(length)
                except ValueError:raise Problem('INVALID_REQUEST')from None
                if n<0:raise Problem('INVALID_REQUEST')
                if n>policy['max_request_bytes']:raise Problem('PAYLOAD_TOO_LARGE')
            count=0
            async def bounded_receive():
                nonlocal count
                value=await receive();count+=len(value.get('body',b''))
                if count>policy['max_request_bytes']:raise MultiPartException('MUSCAN_PAYLOAD_TOO_LARGE')
                return value
            await self.app(scope,bounded_receive,send)
        except Problem as exc:await problem_response(exc)(scope,receive,send)

def image_check(path,media,policy):
    try:
        with Image.open(path)as image:
            if image.format not in ('PNG','JPEG')or {'PNG':'image/png','JPEG':'image/jpeg'}[image.format]!=media:raise Problem('UNSUPPORTED_MEDIA_TYPE')
            w,h=image.size
            if w*h>policy['max_pixels']or max(w,h)>policy['max_side_pixels']:raise Problem('IMAGE_LIMIT_EXCEEDED')
            if min(w,h)<policy['min_side_pixels']or image.mode not in ('RGB','L')or getattr(image,'n_frames',1)!=1 or image.getexif().get(274,1)!=1:raise Problem('INVALID_IMAGE')
        with Image.open(path)as image:image.verify()
        with Image.open(path)as image:image.load()
    except Problem:raise
    except Image.DecompressionBombError:raise Problem('IMAGE_LIMIT_EXCEEDED')from None
    except (OSError,ValueError,RuntimeError,UnidentifiedImageError):raise Problem('INVALID_IMAGE')from None

def options_json(text,policy):
    if not isinstance(text,str)or len(text.encode())>policy['max_options_bytes']:raise Problem('INVALID_REQUEST')
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d:raise ValueError()
            d[k]=v
        return d
    try:
        value=json.loads(text,object_pairs_hook=unique)
        if not isinstance(value,dict)or set(value)-{'engine_bundle_id','image_sha256','purpose','client_song_id'}or not {'engine_bundle_id','image_sha256','purpose'}<=set(value):raise ValueError()
        if 'client_song_id'in value and (not isinstance(value['client_song_id'],str)or not re.fullmatch('[0-9a-f]{32}',value['client_song_id'])):raise ValueError()
        if not isinstance(value['engine_bundle_id'],str)or not re.fullmatch(r'[a-z0-9][a-z0-9._-]{0,63}',value['engine_bundle_id']):raise ValueError()
        if not isinstance(value['image_sha256'],str)or not re.fullmatch('[0-9a-f]{64}',value['image_sha256']):raise ValueError()
        if value['purpose']not in ('page','recovery_crop'):raise ValueError()
        return value
    except (ValueError,TypeError,KeyError,RecursionError):raise Problem('INVALID_REQUEST')from None

def create_app(settings=None,store=None):
    settings=settings or Settings.environment();store=store if store is not None else Store(settings)
    spool=store.root/'spool';spool.mkdir(exist_ok=True);tempfile.tempdir=str(spool)
    @asynccontextmanager
    async def lifespan(app):
        if getattr(store,'cloud',False):
            yield
            return
        with FileLock(settings.data,'api.lock'):
            for p in (store.root/'incoming').glob('*.upload'):p.unlink()
            for p in spool.iterdir():
                if p.is_file():p.unlink()
            yield
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan);app.state.store=store;app.state.settings=settings
    app.add_middleware(Guard,settings=settings,store=store)
    from .install_session import register
    register(app,settings,store)
    @app.exception_handler(Problem)
    async def known_error(request,exc):return problem_response(exc)
    @app.exception_handler(RequestValidationError)
    async def validation_error(request,exc):return problem_response(Problem('INVALID_REQUEST'))
    @app.exception_handler(HTTPException)
    async def http_error(request,exc):
        code='PAYLOAD_TOO_LARGE'if exc.detail=='MUSCAN_PAYLOAD_TOO_LARGE'else'NOT_FOUND'if exc.status_code==404 else'INVALID_REQUEST'
        return problem_response(Problem(code))
    @app.exception_handler(Exception)
    async def unknown_error(request,exc):return problem_response(Problem('SERVICE_UNAVAILABLE',3))
    @app.get('/v1/capabilities')
    async def capabilities(request:Request):
        manifest=settings.manifest()
        return JSONResponse(dict(api_version='v1',recommended_bundle_id=manifest['id'],
              bundles=[dict(bundle=s.bundle(),accepting_new_jobs=s.manifest().get('accepting_new_jobs',True))for s in settings.approved()],
              supported_media_types=['image/png','image/jpeg'],limits=request.state.policy,
              retention=dict(input_policy='delete_before_terminal_state',result_seconds=settings.result_seconds,
                             metadata_seconds=settings.metadata_seconds,idempotency_seconds=settings.idempotency_seconds),
              server_postprocessing='none'),headers={'Cache-Control':'no-store'})
    @app.post('/v1/jobs')
    async def submit(request:Request):
        if not store.ready():raise Problem('SERVICE_UNAVAILABLE',3)
        if not request.headers.get('content-type','').startswith('multipart/form-data;'):raise Problem('UNSUPPORTED_MEDIA_TYPE')
        policy=request.state.policy;temp=store.root/'incoming'/(uuid.uuid4().hex+'.upload')
        try:
            async with request.form(max_files=1,max_fields=1,max_part_size=policy['max_options_bytes'])as form:
                if set(form)!={'image','options'}or any(len(form.getlist(k))!=1 for k in form):raise Problem('INVALID_REQUEST')
                image=form['image'];options=options_json(form['options'],policy)
                if not isinstance(image,UploadFile)or image.content_type not in ('image/png','image/jpeg'):raise Problem('UNSUPPORTED_MEDIA_TYPE')
                sha=hashlib.sha256();length=0
                with temp.open('xb')as out:
                    while chunk:=await image.read(262144):
                        length+=len(chunk)
                        if length>policy['max_image_bytes']:raise Problem('PAYLOAD_TOO_LARGE')
                        sha.update(chunk);out.write(chunk)
                if sha.hexdigest()!=options['image_sha256']:raise Problem('INPUT_HASH_MISMATCH')
                key=request.headers.get('idempotency-key','')
                try:key=str(uuid.UUID(key))
                except ValueError:raise Problem('INVALID_REQUEST')from None
                image_check(temp,image.content_type,policy)
                row,new=store.create(request.state.owner,key,options,temp,policy)
                status=202 if row['state']in ACTIVE else 200
                headers={'Location':'/v1/jobs/'+row['id'],'Cache-Control':'no-store'}
                if status==202:headers['Retry-After']='3'
                return JSONResponse(store.payload(row),status_code=status,headers=headers)
        finally:temp.unlink(missing_ok=True)
    def job_id(value):
        try:
            if str(uuid.UUID(value))!=value:raise ValueError()
        except ValueError:raise Problem('INVALID_REQUEST')from None
        return value
    @app.get('/v1/jobs/{job_id_value}')
    async def get_job(job_id_value:str,request:Request):
        return JSONResponse(store.payload(store.get(request.state.owner,job_id(job_id_value))),headers={'Cache-Control':'no-store'})
    @app.post('/v1/jobs/{job_id_value}/cancel')
    async def cancel(job_id_value:str,request:Request):
        row,status=store.cancel(request.state.owner,job_id(job_id_value));return JSONResponse(store.payload(row),status_code=status,headers={'Cache-Control':'no-store'})
    @app.delete('/v1/jobs/{job_id_value}')
    async def delete(job_id_value:str,request:Request):
        store.delete(request.state.owner,job_id(job_id_value));return Response(status_code=204,headers={'Cache-Control':'no-store'})
    @app.get('/v1/jobs/{job_id_value}/result')
    async def result(job_id_value:str,request:Request):
        row=store.get(request.state.owner,job_id(job_id_value))
        if row['state']in ACTIVE:raise Problem('RESULT_NOT_READY')
        if row['state']=='expired':raise Problem('RESULT_EXPIRED')
        if row['state']=='cancelled':raise Problem('JOB_CANCELLED')
        if row['state']=='failed':
            body=json.loads(row['error']);return JSONResponse(body,status_code=body['status'],media_type='application/problem+json',headers={'Cache-Control':'no-store'})
        try:
            path=store.result_path(row['id'])
            try:data=path.read_bytes()
            finally:
                if getattr(store,'cloud',False):path.unlink(missing_ok=True)
        except OSError:raise Problem('SERVICE_UNAVAILABLE')from None
        sha=hashlib.sha256(data).digest()
        if sha.hex()!=row['result_sha']:raise Problem('SERVICE_UNAVAILABLE')
        return Response(data,media_type='application/vnd.recordare.musicxml+xml',headers={
            'Content-Disposition':'attachment; filename="score.musicxml"','Content-Digest':'sha-256=:'+base64.b64encode(sha).decode()+':',
            'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
    @app.get('/legal')
    async def legal():
        return HTMLResponse('<html lang="ko"><meta charset="utf-8"><h1>MuScan OMR 서버</h1><p>GNU AGPL-3.0</p><p>원본 homr: <a href="https://github.com/liebharc/homr">공식 저장소</a></p><a href="/legal/source.tar.gz">이 서버의 소스·빌드 설명</a> · <a href="/legal/license">라이선스</a></html>')
    @app.get('/legal/license')
    async def license_text():return FileResponse(settings.root/'LICENSE',media_type='text/plain')
    @app.get('/legal/source.tar.gz')
    async def source_download():
        source=settings.root/'artifacts/server-source.tar.gz'
        if not source.exists():raise Problem('SERVICE_UNAVAILABLE')
        return FileResponse(source,media_type='application/gzip',filename='muscan-server-source.tar.gz')
    return app
