"""앱 설치별 공개키 소유 증명. 개인키는 Android Keystore 밖으로 나오지 않는다."""
import base64, hashlib, json, os, re, time
from pathlib import Path
import jwt
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from .errors import Problem

PATH='/v1/installations/session'
KEY_ID='installation-v1'

def canonical(key_id,stamp,nonce):
    return f'muscan-install-session-v1\n{key_id}\n{stamp}\n{nonce}'.encode()

def issue(data,settings,store,peer):
    private=os.getenv('MUSCAN_SESSION_PRIVATE_KEY')
    if not private:raise Problem('SERVICE_UNAVAILABLE',3)
    now=int(time.time())
    # IP 원문은 저장하지 않고 단시간 남용 제한의 해시 키로만 사용한다.
    store.rate('session-ip:'+hashlib.sha256(peer.encode()).hexdigest(),'session',120)
    try:
        if not isinstance(data,dict)or set(data)!={'public_key','timestamp','nonce','signature'}:raise ValueError()
        stamp=data['timestamp'];nonce=data['nonce']
        if type(stamp)is not int or not isinstance(nonce,str)or not re.fullmatch('[0-9a-f]{64}',nonce):raise ValueError()
        if not isinstance(data['public_key'],str)or len(data['public_key'])>512:raise ValueError()
        der=base64.b64decode(data['public_key'],validate=True)
        key=serialization.load_der_public_key(der)
        if not isinstance(key,ec.EllipticCurvePublicKey)or not isinstance(key.curve,ec.SECP256R1):raise ValueError()
        # 동일 키의 다른 인코딩으로 쿼터 식별자가 달라지지 않도록 표준 DER만 허용한다.
        if der!=key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo):raise ValueError()
        key_id=hashlib.sha256(der).hexdigest()
        if not isinstance(data['signature'],str)or len(data['signature'])>128:raise ValueError()
        key.verify(base64.b64decode(data['signature'],validate=True),canonical(key_id,stamp,nonce),ec.ECDSA(hashes.SHA256()))
    except (ValueError,TypeError,KeyError,InvalidSignature):raise Problem('UNAUTHENTICATED')from None
    if abs(now-stamp)>300:raise Problem('CLOCK_SKEW')
    owner='installation:'+key_id
    store.rate(owner,'session',12)
    store.consume_nonce(key_id,nonce,now)
    store.account(owner)  # 차단·등급 정책은 세션 재발급 시에도 유지한다.
    store.touch_installation(owner,now)
    token=jwt.encode({'iss':settings.issuer,'aud':settings.audience,'sub':owner,
                      'scope':'omr:read omr:write','iat':now,'exp':now+3600},
                     Path(private).read_bytes(),algorithm='RS256',headers={'kid':KEY_ID})
    return {'access_token':token,'token_type':'Bearer','expires_at':now+3600,'server_time':now}

def register(app,settings,store):
    from fastapi import Request
    from starlette.responses import JSONResponse
    @app.post(PATH)
    async def session(request:Request):
        try:data=json.loads(await request.body())
        except (ValueError,UnicodeError):raise Problem('INVALID_REQUEST')from None
        try:
            result=issue(data,settings,store,request.client.host if request.client else 'unknown')
        except Problem as exc:
            if exc.code!='CLOCK_SKEW':raise
            return JSONResponse({**exc.payload(),'server_time':int(time.time())},status_code=400,headers={'Cache-Control':'no-store'})
        return JSONResponse(result,headers={'Cache-Control':'no-store'})
