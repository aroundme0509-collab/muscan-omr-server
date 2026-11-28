"""로컬 전용 RSA 인증·TLS 자료와 관리자 등급 설정. 비밀은 저장소에서 제외한다."""
import argparse,datetime,ipaddress,json,os,sys,time
from pathlib import Path
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from muscan_server.config import Settings
from muscan_server.store import Store

def setup():
    run=ROOT/'.run';run.mkdir(exist_ok=True)
    if not(run/'private.pem').exists():
        key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
        (run/'private.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
        (run/'public.pem').write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    if not(run/'tls-cert.pem').exists():
        key=rsa.generate_private_key(public_exponent=65537,key_size=3072);name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'MuScan localhost development')]);now=datetime.datetime.now(datetime.timezone.utc)
        cert=x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number()).not_valid_before(now-datetime.timedelta(minutes=1)).not_valid_after(now+datetime.timedelta(days=30)).add_extension(x509.SubjectAlternativeName([x509.DNSName('localhost'),x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]),False).sign(key,hashes.SHA256())
        (run/'tls-cert.pem').write_bytes(cert.public_bytes(serialization.Encoding.PEM));(run/'tls-key.pem').write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    print('로컬 인증·TLS 준비 완료. 시스템 인증서 저장소에는 설치하지 않았습니다.')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('action',choices=['setup','token','tier']);p.add_argument('--subject',default='local-reviewer');p.add_argument('--tier',choices=['normal','premium'],default='normal');p.add_argument('--output',type=Path);a=p.parse_args()
    if a.action=='setup':setup()
    elif a.action=='tier':Store(Settings.environment()).set_tier(a.subject,a.tier);print('계정 등급 갱신 완료')
    else:
        if a.output is None:raise SystemExit('토큰은 --output 파일로만 저장합니다. 채팅/로그에 출력하지 않습니다.')
        settings=Settings.environment();now=int(time.time());token=jwt.encode({'sub':a.subject,'iss':settings.issuer,'aud':settings.audience,'iat':now,'exp':now+900,'scope':'omr:read omr:write'},(ROOT/'.run/private.pem').read_bytes(),algorithm='RS256')
        a.output.parent.mkdir(parents=True,exist_ok=True);a.output.write_text(token,encoding='utf-8');print('토큰 파일 저장 완료')
