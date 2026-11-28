# MuScan OMR 서버

MuScan에서 사진·PDF 악보를 MusicXML로 변환하는 서버의 공개 소스입니다. 이 스냅샷은 운영 API가 제공한 소스 묶음에서 가져왔습니다.

- 운영 소스: https://muscan-api-5wgu6jjtsa-du.a.run.app/legal
- 원본 소스 묶음 SHA-256: `0191f0d9459f949abe87e8f9df42390ad2b4addce50122a2172e3a54fb3da34a`
- 운영 기록상 API 리비전: `muscan-api-00007-bn2`, 작업자 리비전: `muscan-omr-00007-bcx`
- 기본 엔진: `509-main-22d0570-cpu-fp32-v1`, homr 커밋 `22d0570165f9e70873010e07cd629a1d204f8dbd`
- [GNU AGPL-3.0](LICENSE) · [타사 출처와 고지](THIRD_PARTY.md)

homr는 별도 CLI 프로세스로 실행됩니다. 저장소는 서버 소스, 고정된 homr 원본, 빌드 정의, 의존성 목록 및 모델 다운로드 주소·해시를 제공합니다. 원본 묶음의 상류 벤치마크 SQLite 파일 두 개는 GitHub 사본에서 제외했습니다. 원본 묶음은 위 운영 소스 페이지에서 받을 수 있습니다.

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

