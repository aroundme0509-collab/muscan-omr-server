# 출처와 고지

이 서버의 자체 래퍼·설정·빌드 스크립트는 GNU AGPL-3.0으로 제공한다. LICENSE를 포함한다.

## 원본 엔진

- homr: https://github.com/liebharc/homr
- 고정 커밋: 5eed84636c96eca5ce6d8e2f62580b74e7ed85e8
- 원본은 vendor/homr에 Git 파일 바이트 그대로 포함한다. 원본 라이선스·고지·README를 유지한다.
- 원본의 465 모델 기본 경로에는 공식 480 가중치의 파일 별칭을 배치한다. Python 파일을 수정하지 않는다.
- 원본이 명시한 oemer·Polyphonic-TrOMR·relieur 등의 출처와 고지는 vendor/homr의 기록을 함께 제공한다.

## 가중치

480 encoder/decoder 및 segmentation 308의 공식 다운로드 URL·SHA-256·로드 별칭은 bundles/480/manifest.json에 있다. 해당 URL은 설치/이미지 빌드 준비용이며 실행 중 다운로드하지 않는다. manifest의 출처 확인은 개별 가중치에 별도의 배포 라이선스 선언이 확인됐다는 뜻은 아니다. 모델별 조건은 별도 확인 항목으로 유지한다.

## 표준 스키마

schemas/musicxml-4.0은 W3C Music Notation Community Group의 MusicXML v4.0 공식 XSD다. 각 파일의 저작권·W3C Community Final Specification Agreement 안내를 그대로 보존했다. URL과 해시는 manifest.json에 있다.

## 실행 라이브러리

FastAPI/Starlette, Uvicorn, PyJWT, cryptography, lxml, Pillow, NumPy, OpenCV, ONNX Runtime, RapidOCR, pypdfium2, requests, PyYAML, psutil과 전이 의존성을 사용한다. 정확한 버전은 requirements.lock, 각 배포 패키지의 라이선스는 설치된 dist-info에 보존된다. source archive와 함께 이 파일·Dockerfile·고정 원본·빌드 지침을 제공한다.

로컬 HTTPS의 /legal에서 이 서버의 소스 묶음과 라이선스를 받을 수 있다. 앱 저장소에 서버 소스나 가중치를 복사하지 않는다.

Cloud Run 저장·작업 어댑터에 Google Cloud Firestore/Storage/Tasks Python SDK가 추가됐다. 정확한 버전은 requirements.lock에 포함한다. 원본 homr와 공식 509는 수정하지 않았다.
