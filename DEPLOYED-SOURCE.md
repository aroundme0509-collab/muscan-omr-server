# MuScan OMR 서버

MuScan에서 사진·PDF 악보를 MusicXML로 변환하는 서버의 공개 소스입니다. 이 스냅샷은 운영 API가 제공한 소스 묶음에서 가져왔습니다.

- 운영 소스: https://muscan-api-5wgu6jjtsa-du.a.run.app/legal
- 원본 소스 묶음 SHA-256: `0191f0d9459f949abe87e8f9df42390ad2b4addce50122a2172e3a54fb3da34a`
- 운영 기록상 API 리비전: `muscan-api-00007-bn2`, 작업자 리비전: `muscan-omr-00007-bcx`
- 기본 엔진: `509-main-22d0570-cpu-fp32-v1`, homr 커밋 `22d0570165f9e70873010e07cd629a1d204f8dbd`
- [GNU AGPL-3.0](LICENSE) · [타사 출처와 고지](THIRD_PARTY.md)

homr는 별도 CLI 프로세스로 실행됩니다. 저장소는 서버 소스, 고정된 homr 원본, 빌드 정의, 의존성 목록 및 모델 다운로드 주소·해시를 제공합니다. 원본 묶음의 상류 벤치마크 SQLite 파일 두 개는 GitHub 사본에서 제외했습니다. 원본 묶음은 위 운영 소스 페이지에서 받을 수 있습니다.

## 617 엔진 (2026-12-01 추가, 509와 함께 제공)

새 앱으로 교체하는 동안 운영 기본 엔진은 위 **509**를 유지합니다. 617은 시험 서비스에서 먼저 운영하며, 앱 교체가 끝나면 기본 엔진을 617로 바꿉니다. 바꾼 뒤에도 509로 이미 시작한 작업을 마치도록 509 묶음을 함께 둡니다.

- 엔진: `617-main-e719508-cpu-fp32-v1`, homr 커밋 [`e7195088105cc9329acf62d7ef5d226953dc1f95`](https://github.com/liebharc/homr/tree/e7195088105cc9329acf62d7ef5d226953dc1f95) (수정 없음, [`vendor/homr-617`](vendor/homr-617))
- 묶음: [`bundles/617/manifest.json`](bundles/617/manifest.json) — 원본 파일 216개 해시, 공식 가중치 6개의 다운로드 주소·해시
- 이미지 정의: [`Dockerfile.617`](Dockerfile.617) — 위 509 이미지(`sha256:13767a9a34ed1da43af466c52b21f4cd3326c4e8143bddcd83ff11f898e891d6`) 위에 617 원본·가중치를 더함
- 시험 배포 이미지: `sha256:4d94417f6a26af048f35fe25df4efb8efc2c3eff24d00fc5ed07c02db88604bf` (Cloud Run `muscan-api-next`, `muscan-omr-next`)
- 서버 코드 변경: [`muscan_server/cloud_store.py`](muscan_server/cloud_store.py)의 작업 대기열 이름을 `MUSCAN_QUEUE` 설정값으로 지정할 수 있게 함(설정이 없으면 기존 `muscan-omr`). 시험 서비스가 운영 대기열과 분리된 대기열을 쓰기 위한 변경입니다.

~~~powershell
$env:MUSCAN_BUNDLE = '617'
python tools/fetch_models.py
docker build -f Dockerfile.617 --build-arg BASE=muscan-omr:509-main-22d0570 -t muscan-omr:617 .
~~~

## 모델 복원과 이미지 빌드

Python 3.12와 Docker를 사용합니다. PowerShell에서 두 배포 번들의 가중치를 준비한 뒤 빌드합니다.

~~~powershell
$env:MUSCAN_BUNDLE = '509'
python tools/fetch_models.py
$env:MUSCAN_BUNDLE = '509-main-22d0570'
python tools/fetch_models.py
docker build --build-arg MODEL_BUNDLE=509-main-22d0570 -t muscan-omr:509-main-22d0570 .
~~~
 모델 가중치는 각 [번들 매니페스트](bundles)의 공식 다운로드 주소와 해시를 따릅니다. 운영 자격증명과 사용자 자료는 포함하지 않습니다. 배포 환경은 별도로 구성해야 합니다.

기존 배포 묶음의 초기 480 로컬 실행 안내는 [README.md](README.md)에 보존되어 있습니다. 운영 번들의 식별과 빌드 인자는 이 문서를 기준으로 확인하세요.

