현재 운영 배포의 커밋, 모델 준비, 소스 다운로드는 [운영 배포 안내](DEPLOYED-SOURCE.md)를 참고하세요.

# MuScan OMR 서버

원본 homr 고정 커밋과 공식 480 모델을 별도 CLI 프로세스로 실행하는 서버다. 래퍼는 homr를 import하지 않는다. 후처리·편곡은 수행하지 않는다. 계정 등급별 할당량은 config/policies.json과 관리자 명령으로 관리한다.

## 원본과 모델 준비

tools/prepare_engine.py는 --source에 지정한 공식 Git checkout의 고정 커밋을 vendor/homr에 추출하고 파일을 확인한다. --models에 지정한 공식 480/308 모델을 bundles/480/models에 복사하고 해시를 고정한다. Python 원본은 수정하지 않는다. 모델 다운로드 URL·해시는 bundles/480/manifest.json에 있다. 별도 환경에서 복원할 때 이 URL을 빌드 준비 단계에만 사용한다.

이 저장소의 대응 소스를 복원할 때는 vendor와 manifest가 이미 포함되어 있으므로 `python tools/fetch_models.py`로 고정 가중치를 복원하고 `python tools/prepare_engine.py --aliases-only`를 실행한다. 가중치 다운로드는 이 명시적 준비 도구에만 있으며 작업자 실행 경로에서는 호출하지 않는다.

## PC 실행

Python 3.12 전용 환경에 requirements.lock을 설치한 뒤 `python tools/local_setup.py setup`과 Start-Local.ps1을 실행한다. 개발 인증서는 시스템에 설치하지 않는다. 서버는 https://localhost:8443에만 열린다. 실제 인증 제공자는 아직 연결하지 않았으며 로컬 관리자 도구가 시험 토큰을 파일로 발급한다.

```powershell
.venv/Scripts/python.exe tools/local_setup.py token --subject local-reviewer --output .run/token.txt
.venv/Scripts/python.exe tools/local_setup.py tier --subject local-reviewer --tier premium
```

토큰·개인 키는 출력/커밋하지 않는다. 로컬 시험 발급자는 외부 공개 서비스의 계정 시스템을 대신하지 않는다. 운영 전 issuer/audience/public key를 실제 제공자에 연결한다.

## Docker

로컬 TLS/인증 자료 준비 후 `docker compose build`와 `docker compose up -d`를 실행한다. 이미지 안에 모델·원본·스키마를 미리 포함한다. api와 HTTPS 프록시만 내부 front 네트워크를 공유한다. 프록시에만 호스트 포트 전달용 edge 네트워크를 추가하고 작업자는 network_mode:none이다. 공식 Caddy 실행 파일의 file capability에 맞춰 프록시에만 NET_BIND_SERVICE를 허용한다. API와 작업자는 모든 capability를 제거한다. Docker socket이나 외부 URL을 작업자에 제공하지 않는다. API의 호스트 포트는 공개하지 않고 HTTPS 포트도 기본 localhost에만 바인딩한다.

원본 소스·모델 검사가 실패하면 추론을 시작하지 않는다. 실행 중 파일이 없어서 모델을 내려받는 fallback을 두지 않는다. native PC에서는 프록시 차단과 파일 사전 검사를 보조 방어로 사용하며, OS 수준 무네트워크 격리는 Docker의 network_mode:none에서 검증한다.

모델/이미지를 교체할 때는 기존 미완료 작업을 먼저 같은 묶음으로 마감하고 서비스를 교체한다. 작업자는 자신의 manifest와 다른 묶음으로 저장된 작업을 가져가지 않는다. 이후 여러 묶음을 동시에 제공하려면 해당 묶음별 작업자/스케줄링을 별도 확장한다. 현재는 480 묶음 하나를 제공하며 임의 모델 자동 교체는 수행하지 않는다.

## 자료 처리

이미지·임시 출력은 private work 아래에 있고 결과 성공/실패/취소 표시 전에 작업 폴더를 지운다. 삭제 실패는 finalizing으로 남기고 작업자를 정지해 신규 접수를 막는다. 결과 XML은 24시간, 상태는 7일 보존한다. 재시작 시 중단된 PID의 생성 시각을 확인해 종료하고 입력을 정리한다. HTTP/API 비정상 종료의 미등록 incoming 정리는 단일 API 프로세스의 시작 절차에서 수행한다.

표준 MusicXML 검증 시 원본이 기록한 note/pitch/attributes의 하위 요소 순서를 W3C 순서로 직렬화한다. 값·음표 순서·backup/forward를 바꾸지 않는다. imgpos 위치 주석·DTD·처리명령은 전달본에서 제외한다. 이것은 음악적 오류 보정이 아닌 경계 직렬화다.

## 시험과 소스 제공

`python -m pytest tests -q --basetemp .run/pytest`로 단위·상태 시험을 실행한다. 실제 추론/HTTPS/Docker 시험 증거는 저장소 밖 phase3에 기록한다. `python tools/build_source.py`로 대응 소스를 만들며 /legal에서 제공한다. 가중치는 manifest의 공식 URL·해시로 복원한다. 키·업로드·결과·캐시는 소스 묶음에 포함하지 않는다.

기존 통합 MuScan 앱·모델·원본 악보는 수정하지 않는다. API 계약은 contracts/openapi.yaml에 고정한다. GNU AGPL-3.0과 THIRD_PARTY.md를 참조한다.

