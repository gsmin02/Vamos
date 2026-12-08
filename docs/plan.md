# 바모스 개발 계획

MVP(설계서 7장의 Must 15개)를 끝까지 동작시키고, 품질 검증과 Should 확장까지 가는 계획이다. 기능 목록은 [README.md](README.md), API 계약은 [api.md](api.md), 결정 기록은 [decisions.md](decisions.md)에 있다.

## 1. 진행 규칙

- 작업 단위 하나가 PR 하나다. 기능 목록의 `###` 제목 하나와 같다.
- 브랜치 이름은 `{type}/{단위 ID 소문자}-{짧은 이름}`이다. 예: `feat/s-03-trips`.
- 흐름은 브랜치 → PR → CI 통과 → 리뷰 → 수정 → merge commit이다(D3). 리뷰 주체는 Codex에서 다른 AI 세션의 교차 리뷰로 바뀌었다(D54).
- 완료 기준(Definition of Done)
  - 수용 기준을 모두 만족하고, 테스트로 확인한다.
  - CI가 통과한다.
  - 리뷰 지적을 반영했거나, 반영하지 않은 이유를 PR에 남겼다.
  - 기능 목록에서 구현한 항목을 체크했다.
  - 계약을 바꿨으면 api.md를, 새 결정이 있으면 decisions.md를 같은 PR에서 고쳤다.
- 외부 키나 실기기가 필요한 단위는 fake 구현과 자동 테스트로 먼저 끝낸다. 실제 연동 확인은 키나 기기가 준비되면 PR이나 별도 기록에 남긴다(D11).

## 2. 마일스톤

| ID | 목표 | 완료 기준 | 작업 단위 | 설계서 17.1 |
|---|---|---|---|---|
| M0 | 기반 준비 | 문서 체계와 API 계약 확정, 앱·서버 골격, CI 통과 | P0 | 9주차 준비 |
| M1 | 여행방과 참여 | 앱에서 여행방 생성 → 초대 → 닉네임 참여 | S-01~S-04, A-01~A-03, O-01 | 9주차 |
| M2 | 공유 수집과 장소 확정 | 붙여넣기·공유 메뉴 → 장소 확인 → 후보 저장, 중복 통합 | R-01~R-04, S-05~S-07, A-04~A-07 | 10주차 |
| M3 | 의사 표시와 확정 | Must 15개 동작: 의사 표시, 집계, 방장 확정 | S-08~S-11, A-08~A-10 | 10~11주차 |
| M4 | 품질 검증. 실기기 E2E(D11)와 링크 실측(D53)은 오너 확인 | 호출 제한·캐시, 통합·권한 테스트, 링크 30건 측정, 실기기 E2E, 비밀 정보 검사 | Q-01~Q-05 | 12주차 |
| M5 | 확장(Should). 범위 제외(D52) | FR-007, FR-008, FR-013, FR-019 | X-01~X-05 | 11~13주차 |

Should(M5)는 Must(M1~M3)가 끝난 뒤 시작한다(설계서 R7). FR-020(Could)은 이번 계획에 넣지 않는다. M5는 2026-12-08 오너 결정으로 이번 MVP에서 하지 않는다([D52](decisions.md#d52-확장m5-범위-제외)). 완료 결과는 [result.md](result.md)에 있다.

## 3. 레인과 병렬 진행

### 3.1 레인

| 레인 | 접두사 | 작업 디렉터리 | 주로 다루는 곳 |
|---|---|---|---|
| 서버 코어 | S | server | `api/`, `services/`, `repositories/`, `core/`, `main.py` |
| 서버 해석 | R | server | `resolver/`, `adapters/`. DB와 API 없이 순수 모듈로 만든다 |
| 앱 | A | app | `src/app/` 화면, `src/` 모듈 |
| 품질 | Q | server, app, CI | 테스트, 측정, CI |
| 확장 | X | server 또는 app | Should 기능 |
| 운영 | O | server, docs | 개발용 주소와 실행 문서 |

앱 단위는 api.md만 보고 API를 모킹해 만든다. 그래서 서버 단위가 끝나기를 기다리지 않는다. 실제 서버와의 연결은 Q-04에서 확인한다.

### 3.2 동시에 진행할 수 있는 묶음

같은 차례의 단위는 각자 맡은 파일이 겹치지 않아 동시에 진행할 수 있다. 겹칠 수 있는 곳은 3.3의 공용 파일뿐이고, 공용 파일은 그 규칙대로만 고친다. 각 단위는 의존 단위가 병합된 뒤 시작한다.

| 차례 | 서버 코어(S) | 서버 해석(R)·운영(O)·품질(Q) | 앱(A) |
|---|---|---|---|
| 1 | S-01 | R-01, R-02, R-03, R-04, O-01 | A-01, A-04 |
| 2 | S-02 | Q-05 | A-02, A-03, A-05, A-07, A-08, A-09, A-10 |
| 3 | S-03 | | A-06 |
| 4 | S-04, S-05 | | |
| 5 | S-06 | | |
| 6 | S-07 | Q-03 | |
| 7 | S-08 | Q-01 | |
| 8 | S-09, S-10 | | |
| 9 | S-11 | | |
| 10 | | Q-02 | |
| 11 | | Q-04 | |
| M3 이후 | X-01, X-02, X-03 | | X-04, X-05 |

- 임계 경로는 S-01 → S-02 → S-03 → S-05 → S-06 → S-07 → S-08 → S-10 → S-11 → Q-02 → Q-04다. 서버 코어 레인을 한 작업자가 이어서 맡고, 해석·앱 레인을 다른 작업자가 동시에 맡으면 가장 빠르다.
- 앱 레인은 차례 2부터 거의 모든 화면을 동시에 만들 수 있다. A-06만 A-04(라이브러리 결정)와 A-05(S5 화면)를 기다린다.
- S-08이 후보 요약과 의사 집계 함수를 만들고, S-09·S-10·S-11은 그 함수를 가져다 쓴다. 그래서 S-09와 S-10은 S-08 뒤에 동시에 진행한다.
- X 단위는 기술적으로는 더 일찍 시작할 수 있지만, Must가 끝난 뒤 시작한다(설계서 R7). 다섯 단위는 서로 동시에 진행할 수 있다. X-04, X-05는 Must 화면(A-06~A-09)을 고치므로 그 화면이 병합된 뒤에 한다.

### 3.3 여러 단위가 함께 쓰는 파일

단위가 새로 만든 모듈은 그 단위가 맡는다. 다른 단위는 가져다 쓰기만 하고, 고쳐야 하면 의존 관계를 두어 순서대로 진행한다. 아래 파일만 여러 단위가 함께 고친다.

| 파일 | 규칙 |
|---|---|
| `server/src/vamos/main.py` | 단위마다 라우터 등록 한 줄을 더한다. S-02는 앱 생성 시 공통 예외 처리기와 기기 인증·오류 미들웨어를 등록한다. 오류 미들웨어가 기기 인증 미들웨어를 감싸도록 기기 인증을 먼저 등록한다. R-04는 자체 모듈의 수명주기 함수를 가져와 `FastAPI`의 `lifespan` 인자에 연결한다. S-04는 접근 로그 필터 등록도 더한다. 동시에 진행한 단위끼리 충돌하면 각 단위의 등록을 모두 남긴다 |
| `server/src/vamos/core/errors.py` | S-02가 api.md의 오류 코드를 모두 정의한다. 이후 단위는 고치지 않는다 |
| `server/src/vamos/repositories/models.py` | S-01이 Must 테이블을 모두 만든다. 이후 테이블을 더하는 단위는 X-03(Comment)뿐이다 |
| `server/tests/conftest.py` | S-01~S-03이 공용 픽스처(앱, DB, 인증 사용자, 여행방)를 만든다. 이후 단위는 픽스처를 자기 테스트 파일에 둔다 |
| `server/src/vamos/core/config.py`, `server/.env.example` | 설정을 더하는 단위(R-04, X-01, X-02)만 고치고 두 파일을 같이 고친다(`tests/test_config.py`가 검사). 충돌하면 양쪽 항목을 모두 남긴다 |
| `app/src/api/` | A-01이 api.md의 JSON 응답 엔드포인트(Should 포함)의 타입과 함수를 만든다. 화면 단위는 고치지 않는다 |
| `app/src/app/_layout.tsx` | P0가 만들고 A-01이 앱 전체 설정(기기 등록 등)을 더한다. 화면 단위는 고치지 않고, 제목은 자기 화면 파일 안에서 `Stack.Screen`으로 정한다 |
| `package.json`·`package-lock.json`, `pyproject.toml`·`uv.lock` | 의존성을 더한 단위끼리 충돌하면 나중에 병합하는 쪽이 `npm install` 또는 `uv lock`으로 잠금 파일을 다시 만든다 |
| `.github/workflows/ci.yml` | S-01(PostgreSQL 테스트)과 Q-05(비밀 정보 검사)만 고친다. 그래서 Q-05는 S-01 뒤에 한다 |
| `README.md` | 실행 방법이 바뀐 단위(A-01, O-01 등)가 해당 절만 고친다 |
| `docs/README.md` | 자기 단위의 체크박스만 고친다 |
| `docs/api.md` | 계약을 바꿀 때만 고친다(api.md 10장) |
| `docs/decisions.md` | 결정을 남기는 단위(미결 항목을 정하는 S-01, O-01, R-04, A-04, Q-01, X-01, X-05 등)가 요약 표 한 행과 본문 한 절을 더한다. 번호는 병합 순서로 정한다. 나중에 병합하는 단위가 충돌을 풀 때 다음 번호로 바꾸고, 그 번호를 쓴 자기 문서도 같이 고친다 |
| `docs/test-matrix.md` | Q-02가 만든다. TC-19 행은 X-01의 테스트를 적는다. X-01이 먼저 병합되면 Q-02가, 나중이면 X-01이 채운다 |

### 3.4 앱 화면 경로

Expo Router는 파일 경로가 곧 화면 주소다. 화면 단위는 자기 경로 파일만 만든다. 경로 파일에는 화면만 두고, 그 화면의 컴포넌트·훅·모듈은 `app/src/` 아래 기능별 폴더에 둔다(설계서 9.5의 `src/share/`와 같은 방식).

| 화면 | 경로 파일(`app/src/app/` 아래) | 모듈 폴더(`app/src/` 아래) | 단위 |
|---|---|---|---|
| S2 여행방 목록 | `index.tsx` | `trips/` | A-02 |
| S3 여행방 만들기 | `trips/new.tsx` | `trips/` | A-02 |
| S4 초대 공유 | `trips/[tripId]/invite.tsx` | `trips/` | A-02 |
| S1 닉네임 입력(초대) | `join/[token].tsx` — 딥링크 `vamos://join/{token}` | `join/` | A-03 |
| S5 공유 받기 | `share.tsx` | `share/` | A-05, A-06 |
| S6 장소 확인 | `shares/[shareId].tsx` | `resolve/` | A-07 |
| 미확인 목록 | `trips/[tripId]/unresolved.tsx` | `resolve/` | A-07 |
| S7 후보 목록 | `trips/[tripId]/index.tsx` | `candidate-list/` | A-08 |
| S8 후보 상세·의사 표시 | `candidates/[candidateId].tsx` | `candidate-detail/` | A-09 |
| S9 결과 | `trips/[tripId]/results.tsx` | `results/` | A-10 |
| S10 확정 목록 | `trips/[tripId]/decisions.tsx` | `results/` | A-10 |

## 4. 작업 단위 요약

키·기기 열의 "없음"은 외부 키와 실기기 없이 끝까지 검증할 수 있다는 뜻이다. 그 밖의 단위는 5장에 대체 검증 방법을 적었다.

요구사항 열에는 5장 요구사항의 FR·NFR 번호를 모두 옮긴다. 테스트 케이스(TC), 사용자 스토리(US), 괄호 안 설명은 5장에만 적는다.

| ID | 이름 | 디렉터리 | 요구사항 | 의존 | 키·기기 | 같은 차례 |
|---|---|---|---|---|---|---|
| P0 | 저장소·문서·개발 골격 | repo | NFR-004, NFR-009 | — | 없음 | — |
| S-01 | DB 기반과 데이터 모델 | server | NFR-009, 13.2, FR-012, FR-014~FR-016, NFR-002 | P0 | 없음 | 1 |
| S-02 | 공통 오류 형식과 기기 인증 | server | FR-014, NFR-005, NFR-007 | S-01 | 없음 | 2 |
| S-03 | 여행방 생성·조회 | server | FR-004, FR-006, FR-009, FR-010, FR-014, NFR-005 | S-02 | 없음 | 3 |
| S-04 | 초대와 참여 | server | FR-014, NFR-005 | S-03 | 없음 | 4 |
| A-01 | 앱 기반 | app | FR-014, NFR-004 | P0 | 없음 | 1 |
| A-02 | 여행방 화면(S2~S4) | app | FR-009, FR-014, FR-006 | A-01 | 없음 | 2 |
| A-03 | 초대 참여(S1, 딥링크) | app | FR-014 | A-01 | 시뮬레이터 | 2 |
| O-01 | 개발용 HTTPS 주소 | server | 9.4, 17.1 | P0 | 터널 도구 | 1 |
| R-01 | 출처 판별과 링크 정규화 | server | FR-001, FR-002, FR-003 | P0 | 없음 | 1 |
| R-02 | 안전한 링크 메타데이터 조회 | server | FR-003, NFR-006, NFR-007 | P0 | 없음 | 1 |
| R-03 | 규칙 기반 단서 추출 | server | FR-003, FR-006 | P0 | 없음 | 1 |
| R-04 | 장소 검색 어댑터와 범주 추천 | server | FR-004, FR-011, NFR-004, NFR-008, NFR-009 | P0 | Kakao 키(선택) | 1 |
| S-05 | 공유 항목 저장 | server | FR-001, FR-002, FR-006, NFR-001, NFR-002 | S-03, R-01 | 없음 | 4 |
| S-06 | 기본 해석과 재검색 | server | FR-002~FR-007, NFR-001, NFR-002, NFR-006 | S-05, R-02, R-03, R-04 | 없음 | 5 |
| S-07 | 장소 확정과 중복 통합 | server | FR-005, FR-011, FR-012 | S-06 | 없음 | 6 |
| A-04 | 공유 수신 기술 검증 | app | FR-001, R3 | P0 | 실기기·개발 빌드 | 1 |
| A-05 | 붙여넣기 등록과 임시 보관함 | app | FR-002, NFR-002 | A-01 | 없음 | 2 |
| A-06 | 공유 메뉴 수신(S5) | app | FR-001, NFR-003 | A-04, A-05 | 실기기·개발 빌드 | 3 |
| A-07 | 장소 확인 화면(S6, 미확인 목록) | app | FR-003~FR-006, FR-011, FR-012, NFR-003 | A-01 | 없음 | 2 |
| S-08 | 후보 목록·상세·수정 | server | FR-010, FR-011, FR-012, FR-016 | S-07 | 없음 | 7 |
| S-09 | 의사 표시 | server | FR-015, FR-016, FR-018 | S-08 | 없음 | 8 |
| S-10 | 집계 결과 | server | FR-017 | S-08 | 없음 | 8 |
| S-11 | 방장 확정 | server | FR-018, NFR-005 | S-10 | 없음 | 9 |
| A-08 | 후보 목록 화면(S7) | app | FR-010 | A-01 | 없음 | 2 |
| A-09 | 후보 상세·의사 표시 화면(S8) | app | FR-011, FR-012, FR-015, FR-016, NFR-007 | A-01 | 없음 | 2 |
| A-10 | 결과·확정 목록 화면(S9, S10) | app | FR-017, FR-018 | A-01 | 없음 | 2 |
| Q-01 | 호출 제한과 캐시 | server | NFR-007, NFR-008 | S-07 | 없음 | 7 |
| Q-02 | API 통합·권한 테스트 | server | NFR-005, 18.1, 18.2 | S-04, S-09, S-11 | 없음 | 10 |
| Q-03 | 링크 테스트 세트 측정 | server | 2.5, NFR-001 | S-06 | Kakao 키·네트워크 | 6 |
| Q-04 | 실기기 E2E | app | 18.1, NFR-003, R5 | M1~M3 전체, O-01, Q-02 | 실기기 2대 이상 | 11 |
| Q-05 | 비밀 정보 검사 | repo | NFR-004 | S-01 | 없음 | 2 |
| X-01 | AI로 다시 찾기 | server | FR-007, NFR-001 | S-06, M3 | Anthropic 키(선택) | M3 이후 |
| X-02 | 스크린샷 글자 인식 | server | FR-008, NFR-008 | S-06, Q-01, M3 | Google Cloud 키(선택) | M3 이후 |
| X-03 | 후보 의견 | server | FR-019 | S-07, M3 | 없음 | M3 이후 |
| X-04 | 앱 AI로 다시 찾기·스크린샷 | app | FR-007, FR-008, NFR-001 | A-06, A-07, M3 | 없음 | M3 이후 |
| X-05 | 앱 지도 보기·의견 | app | FR-013, FR-019, NFR-007 | A-08, A-09, M3 | 지도 SDK 키(방식에 따라) | M3 이후 |

## 5. 작업 단위 상세

수용 기준은 PR을 병합할 수 있는 조건이다. 파일은 새로 만들거나 고치는 주요 파일이다. 경로는 서버 단위면 `server/src/vamos/`, 앱 단위면 `app/` 기준이다. `server/`, `app/`, `docs/`, `.github/`로 시작하는 경로는 저장소 기준이다.

### M0 기반 준비

#### P0 저장소·문서·개발 골격

- 목표: 저장소를 연결하고 문서 체계, API 계약, 개발 계획, 앱·서버 골격, CI를 갖춘다.
- 요구사항: NFR-004, NFR-009
- 파일: `README.md`, `docs/`, `.github/`, `.gitignore`, `docker-compose.yml`, `server/`, `app/`
- 수용 기준
  - 서버: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, `uv run pytest`가 통과하고 `GET /health`가 200이다.
  - 앱: `npm run typecheck`, `npm run lint`, `npm run format:check`, `npm test`가 통과하고 첫 화면 렌더 테스트가 있다.
  - PR에서 CI가 통과한다.
  - 공개 저장소에 발표 산출물, 개인 식별 번호, 연락처, 비밀값이 없다(D1, D5, D6).

### M1 여행방과 참여

#### S-01 DB 기반과 데이터 모델

- 목표: 설계서 13.2의 Must 테이블과 마이그레이션, 테스트용 DB 기반을 만든다.
- 요구사항: NFR-009, 13.2. 제약은 FR-012, FR-014, FR-015, FR-016, NFR-002와 연결된다.
- 파일: `repositories/db.py`, `repositories/models.py`, `server/alembic/`, `server/tests/conftest.py`, `.github/workflows/ci.yml`
- 의존: P0
- 키·기기: 없음
- 수용 기준
  - `uv run alembic upgrade head`가 SQLite와 docker compose의 PostgreSQL에서 모두 성공한다.
  - 설계서 13.2에 더해 SharedItem에 `client_request_id`(UUID)를 둔다(D22).
  - 제약 위반이 DB 오류가 되는 테스트가 있다: 같은 여행방·장소의 후보 2개, 같은 후보·사용자의 의사 2개, HARD인데 hard_reason 없음, 같은 여행방 닉네임 중복, 같은 여행방·`client_request_id`의 공유 항목 2개, 같은 여행방에서 버리지 않은 같은 정규화 링크 2개.
  - 정규화 링크 제약은 DISCARDED를 뺀 부분 유니크 인덱스다. 버린 항목과 같은 링크는 다시 저장할 수 있다.
  - 테스트는 매번 빈 DB에서 시작한다.
  - DB 드라이버와 마이그레이션 세부를 decisions.md에 기록한다(미결 항목).
  - CI에 PostgreSQL 서비스 컨테이너로 같은 테스트를 도는 작업이 있다.

#### S-02 공통 오류 형식과 기기 인증

- 목표: 모든 API가 쓰는 오류 형식과 기기 토큰 인증을 만든다.
- 요구사항: FR-014, NFR-005, NFR-007, 16.1
- 파일: `core/errors.py`, `core/auth.py`, `api/devices.py`, `main.py`, `server/tests/test_errors.py`, `server/tests/test_devices.py`
- 의존: S-01
- 키·기기: 없음
- 수용 기준
  - api.md 3장의 오류 코드가 모두 정의돼 있고, 오류 응답이 `{"error": {"code", "message", "field"}}` 형식이다.
  - 요청 검증 실패는 422 `INVALID_INPUT`이고 `field`에 문제 필드가 들어간다.
  - 예상하지 못한 예외는 500 `INTERNAL_ERROR` 형식으로 나간다. 로그에는 오류 코드가 남고 토큰과 공유 텍스트 원문은 남지 않는다.
  - `POST /v1/devices`는 201과 토큰을 주고, DB에는 SHA-256 해시만 있다.
  - 토큰 없음과 잘못된 토큰은 401 `UNAUTHORIZED`다.

#### S-03 여행방 생성·조회

- 목표: 여행방을 만들고 조회한다. 지역 목록을 제공한다.
- 요구사항: FR-004(지역 검색 범위), FR-006(미확인 수), FR-009, FR-010, FR-014(초대 토큰 발급), NFR-005, TC-10, TC-17
- 파일: `core/regions.py`, `core/permissions.py`(멤버 확인), `api/regions.py`, `api/trips.py`, `services/trip_service.py`, `repositories/trip_repo.py`, `server/tests/test_trips.py`
- 의존: S-02
- 키·기기: 없음
- 수용 기준
  - 생성 요청자가 HOST 멤버가 되고, 응답에 초대 토큰 원문이 있으며, DB에는 해시만 있다.
  - 이름·지역명(0자, 1자, 30자, 31자), 닉네임(1자, 2자, 12자, 13자), 종료일 < 시작일, 없는 지역 코드의 경계값 테스트가 있다.
  - 비멤버의 상세 조회는 403 `NOT_A_MEMBER`(TC-17), 없는 ID는 404 `NOT_FOUND`다.
  - 목록과 상세의 `unresolved_count`가 D18 규칙과 맞다.

#### S-04 초대와 참여

- 목표: 초대 링크 재발급, 닉네임 참여, 초대 안내 페이지를 만든다.
- 요구사항: FR-014, NFR-005, TC-10, TC-20, 16.1(로그)
- 파일: `api/invites.py`, `api/invite_page.py`, `services/invite_service.py`, `repositories/trip_repo.py`, `core/permissions.py`(방장 확인 추가), `core/access_log.py`(접근 로그 필터), `main.py`(필터 등록), `server/tests/test_invites.py`. 동시에 진행하는 S-05는 이 파일들을 고치지 않는다.
- 의존: S-03
- 키·기기: 없음
- 수용 기준
  - 재발급 뒤 이전 토큰으로 참여하면 410 `INVITE_EXPIRED`다(TC-20). 30일이 지난 토큰과 없는 토큰도 410이다.
  - 같은 여행방 닉네임 중복은 409 `NICKNAME_TAKEN`, 이미 멤버인 사용자의 재참여는 200이다.
  - 방장이 아닌 멤버의 재발급은 403 `HOST_ONLY`다.
  - `GET /i/{token}`은 유효한 토큰에 200 HTML(`vamos://join/{token}` 링크 포함), 무효 토큰에 410 HTML을 준다.
  - `Invite.url`은 `PUBLIC_BASE_URL` 설정값 뒤에 `/i/{token}`을 붙인 주소다. 설정을 바꾼 테스트로 확인한다.
  - 앱이 Uvicorn 접근 로그(`uvicorn.access`)에 필터를 달아 초대 토큰 자리를 가린다. 필터는 앱을 만들 때 등록해 README의 기본 실행 명령에도 적용된다(D21).
  - 참여 성공(201·200)·만료(410)와 안내 페이지(200·410) 요청에서 서버 로그에 토큰 원문이 없다. 접근 로그는 Uvicorn 접근 로그 형식의 기록을 필터에 통과시켜 확인한다.

#### A-01 앱 기반

- 목표: 앱이 서버와 대화하는 기반(API 클라이언트, 기기 등록, 오류 처리)을 만든다.
- 요구사항: FR-014, NFR-004, 12.4, 16.1
- 파일: `src/api/`, `src/auth/`, `src/app/_layout.tsx`, 오류 코드별 안내 문구, `.env.example`
- 의존: P0(api.md)
- 키·기기: 없음
- 수용 기준
  - api.md 5장에서 JSON 응답을 반환하는 모든 엔드포인트에 타입이 있는 함수가 있다. `GET /i/{invite_token}`의 응답은 브라우저가 여는 HTML 페이지다.
  - `PATCH /v1/candidates/{candidate_id}` 함수는 넘긴 필드만 보내고, 생략과 `null`을 구분한다(D24).
  - 오류 응답을 `code`, `message`, `field`로 해석한다.
  - 첫 실행 때 기기를 등록하고 토큰을 기기 보안 저장소(expo-secure-store)에 둔다. 401이면 토큰을 지우고 한 번 다시 등록한다.
  - fetch를 모킹한 테스트로 성공, 오류, 401 재등록을 확인한다.
  - API 기본 주소는 `EXPO_PUBLIC_API_BASE_URL`에서 읽고, 앱 번들에는 외부 API 키가 없다.

#### A-02 여행방 화면

- 목표: S2 여행방 목록, S3 여행방 만들기, S4 초대 공유를 만든다.
- 요구사항: FR-009, FR-014, FR-006, US-03
- 파일: `src/app/index.tsx`, `src/app/trips/new.tsx`, `src/app/trips/[tripId]/invite.tsx`, `src/trips/`
- 의존: A-01
- 키·기기: 없음
- 수용 기준
  - 목록 카드에 미확인 배지(`unresolved_count`)가 보인다.
  - 만들기 화면이 입력 규칙 위반과 서버 422 `field`를 입력란에 표시한다.
  - 초대 화면이 링크 복사와 공유 시트를 호출하고, 방장에게만 재발급 버튼을 보여 준다. 최근 초대 링크는 기기에 보관한다(D13).
  - API를 모킹한 렌더·상호작용 테스트가 있다.

#### A-03 초대 참여

- 목표: 초대 딥링크로 들어온 사람이 닉네임만 입력해 참여한다.
- 요구사항: FR-014, US-03, TC-10, TC-20
- 파일: `src/app/join/[token].tsx`, `src/join/`. 앱 스킴 `vamos`는 P0에서 `app.json`에 설정했다.
- 의존: A-01
- 키·기기: iOS 시뮬레이터 또는 Android 에뮬레이터의 개발 빌드
- 키·기기 없이 검증: Expo Router 테스트 도구로 `/join/{token}` 경로를 렌더해 410·409·422 처리와 참여 후 이동을 확인한다.
- 수용 기준
  - `vamos://join/{token}`이 닉네임 화면을 연다(시뮬레이터에서 `xcrun simctl openurl` 또는 `adb shell am start`로 확인하고 PR에 기록).
  - 만료 초대는 "만료된 초대예요", 닉네임 중복·길이 오류는 입력란에 표시한다.
  - 참여하면 여행방 화면(`/trips/{tripId}`)으로 이동한다.

#### O-01 개발용 HTTPS 주소

- 목표: 실기기가 개발 서버에 HTTPS로 접속할 주소를 준비한다. 초대 링크가 이 주소로 열리는지는 초대 API가 생긴 뒤 S-04(`Invite.url`)와 Q-04(실기기 참여)에서 확인한다.
- 요구사항: 설계서 9.4(배포 미정), 16.1(로그), 17.1(9주차 개발용 HTTPS 주소)
- 파일: 루트 `README.md`의 실행 방법, 필요하면 `server/scripts/`
- 의존: P0
- 키·기기: 터널 도구(예: 계정 없이 쓰는 Cloudflare 임시 터널) 또는 무료 PaaS 계정
- 키·기기 없이 검증: 로컬 주소로 `/health`를 확인한다.
- 수용 기준
  - 공개 HTTPS 주소에서 `/health`가 200이다.
  - `PUBLIC_BASE_URL`을 그 주소로 두는 방법과, 주소가 바뀔 때 다시 설정하는 방법을 문서에 적는다. 선택한 방식은 decisions.md에 기록한다.
  - 터널·프록시가 요청 경로를 기록하면 초대 경로(`/i/`, `/v1/invites/`)의 토큰 자리를 가리거나 요청 로그를 끈다. 임의 토큰 경로(`/i/test-token`)로 요청해 로그에 토큰이 남지 않음을 확인하고 설정을 문서에 적는다(D21).

### M2 공유 수집과 장소 확정

#### R-01 출처 판별과 링크 정규화

- 목표: 공유 텍스트에서 링크를 찾고, 출처를 판별하고, 캐시 키로 쓸 정규화 링크를 만든다.
- 요구사항: FR-001, FR-002, FR-003, TC-11, 16.1
- 파일: `resolver/source_parser.py`, `server/tests/test_source_parser.py`
- 의존: P0
- 키·기기: 없음
- 수용 기준
  - 출처별 링크 표 테스트가 있다: 인스타그램(게시물, 릴스), 네이버 블로그(PC, 모바일), 네이버 지도(`naver.me`, `map.naver.com`), 카카오맵(`kko.to`, `place.map.kakao.com`, `map.kakao.com`), 그 밖의 웹.
  - 추적 파라미터(`utm_*`, `igsh`, `igshid` 등)를 지운 정규화 링크가 같으면 같은 링크로 본다.
  - 텍스트 속 첫 http/https 링크를 찾는다. http/https가 아니거나 2048자를 넘으면 거부한다.

#### R-02 안전한 링크 메타데이터 조회

- 목표: SSRF를 막으면서 공개 메타데이터만 읽는다.
- 요구사항: FR-003, NFR-006, NFR-007, TC-12, TC-18
- 파일: `resolver/link_fetcher.py`, `server/tests/test_link_fetcher.py`
- 의존: P0
- 키·기기: 없음
- 키·기기 없이 검증: DNS 해석기를 주입한 가짜로 바꾸고, HTTP는 모킹한 전송 계층으로 테스트한다. 테스트는 실제 네트워크를 쓰지 않는다.
- 수용 기준
  - `http://127.0.0.1`, `http://169.254.169.254`, 사설 대역, IPv6 내부 대역을 막는다(TC-18).
  - 외부 주소에서 내부 주소로 가는 리다이렉트를 막고, 네 번째 리다이렉트에서 멈춘다.
  - 해석한 IP로만 연결한다(DNS 재바인딩 방지).
  - 1MB를 넘는 응답과 3초를 넘는 요청은 실패로 끝난다(TC-12).
  - og:title, og:description, title만 읽는다. 문자 인코딩이 다른 페이지(EUC-KR 등)도 읽는다.
  - 인스타그램 oEmbed는 쓰지 않는다(설계서 16.3).

#### R-03 규칙 기반 단서 추출

- 목표: 텍스트에서 상호명·지점·지역 단서를 규칙으로 뽑는다.
- 요구사항: FR-003, FR-006, TC-02, 10.2
- 파일: `resolver/clue_extractor.py`, `server/tests/test_clue_extractor.py`
- 의존: P0
- 키·기기: 없음
- 수용 기준
  - "📍○○커피 해운대점"에서 name=○○커피, branch=해운대점을 뽑는다(TC-02).
  - 따옴표 안 상호, 해시태그, 지역명, "상호 + ○○점" 규칙 테스트가 있다.
  - 카카오맵·네이버 지도 공유 텍스트 예시에서 장소명·주소를 뽑는다. 실제 공유 텍스트는 A-04에서 모은 예시로 보강한다.
  - 단서가 없으면 빈 목록이다.

#### R-04 장소 검색 어댑터와 범주 추천

- 목표: 장소 검색을 인터페이스 뒤에 두고 fake와 Kakao Local 구현을 만든다.
- 요구사항: FR-004, FR-011, NFR-004, NFR-008, NFR-009, TC-01, TC-13, 13.3
- 파일: `adapters/place_search.py`, `adapters/kakao_local.py`, `adapters/fake_place_search.py`, `adapters/place_search_lifespan.py`, `core/config.py`, `server/.env.example`, `server/tests/test_place_search.py`
- 의존: P0
- 키·기기: 실제 호출에는 `KAKAO_REST_API_KEY`가 필요하다.
- 키·기기 없이 검증: Kakao 응답 형식의 고정 데이터를 모킹한 전송 계층으로 돌려준다. fake 구현은 고정 데이터로 결정적인 결과를 낸다.
- 수용 기준
  - 결과는 최대 5개이고, 여행 지역의 사각 범위로 좁히거나 지역명을 검색어에 붙인다.
  - 시간 초과·429·5xx는 1회 재시도 후 실패를 알린다(TC-13).
  - 카카오 그룹 코드 → 범주 표(13.3) 테스트가 있다.
  - `PLACE_SEARCH_PROVIDER=kakao`인데 키가 없으면 서버가 기동 단계에서 실패한다.
  - 키가 있으면 실제 검색 1건을 수동으로 확인하고 PR에 기록한다. Kakao 쿼터와 캐시 허용 조건 확인 결과를 decisions.md에 남긴다(NFR-008).

#### S-05 공유 항목 저장

- 목표: 외부 호출 없이 공유 항목을 저장하고 목록·버리기를 제공한다.
- 요구사항: FR-001, FR-002, FR-006, NFR-001(저장 2초), NFR-002, TC-11
- 파일: `api/shares.py`, `services/share_service.py`, `repositories/share_repo.py`, `server/tests/test_shares.py`
- 의존: S-03, R-01
- 키·기기: 없음
- 수용 기준
  - 저장은 201 RECEIVED이고, 저장 중 외부 어댑터를 부르지 않는다(테스트로 확인). 응답 시간 목표 2초(NFR-001)는 Q-03에서 잰다.
  - `url`이 링크가 아니면 400 `INVALID_URL`(TC-11)이다. 빈 공유, 2000자 초과 텍스트, 없거나 UUID가 아닌 `client_request_id`는 422 `INVALID_INPUT`이다.
  - 같은 `client_request_id`로 다시 보내면 처음 항목을 200과 `duplicate: false`로 준다. 링크 없이 같은 장소명을 다른 `client_request_id`로 보내면 항목이 두 개다(D22).
  - 같은 링크를 다시 공유하면 200과 `duplicate: true`로 기존 항목을 준다. 기존 항목이 CONFIRMED면 `candidate_id`가 있다.
  - 같은 링크를 동시에 처음 저장해도 항목은 하나이고 두 응답의 `share_id`가 같다. 버린 링크를 다시 공유하면 새 항목(201)이다.
  - 상태 필터(여러 값), 버리기 전이, 확정 항목 버리기 409, 비멤버 403 테스트가 있다.

#### S-06 기본 해석과 재검색

- 목표: 공유 항목을 해석해 장소 검색 결과를 주고, 검색어를 고쳐 다시 검색한다.
- 요구사항: FR-002(링크 없는 텍스트의 검색어), FR-003~FR-006, FR-007(LLM이 없을 때 `mode=ai`), NFR-001, NFR-002, NFR-006, TC-01, TC-12, TC-13, TC-18
- 파일: `services/resolve_service.py`, `api/shares.py`, `server/tests/test_resolve.py`
- 의존: S-05, R-02, R-03, R-04
- 키·기기: 없음(fake 장소 검색과 모킹한 링크 조회)
- 수용 기준
  - 카카오맵 링크는 장소 ID가 같은 결과가 1순위다(TC-01).
  - 메타데이터를 얻지 못해도(3초 초과, 내부 주소) 공유 텍스트에 단서가 있으면 그 단서로 검색을 이어 간다. 같은 메타데이터 시간 초과로 두 경우를 나눠 테스트한다. 지도 앱 공유 텍스트에 상호가 있으면 검색 결과를 주고, 텍스트에도 단서가 없으면 공유 항목을 유지한 채 NEEDS_INPUT(`METADATA_UNAVAILABLE`)이다(TC-12, TC-18).
  - 단서 없음, 결과 없음, 장소 검색 429·시간 초과는 공유 항목을 유지한 채 NEEDS_INPUT과 api.md 4장의 `fail_reason`으로 응답한다(TC-13).
  - 전체 해석이 5초 예산을 넘으면 NEEDS_INPUT(`EXTERNAL_TIMEOUT`)이다.
  - 링크 없는 100자 텍스트는 그대로 검색어가 된다. 101자 텍스트는 단서로 검색어를 만들고, 단서가 없으면 NEEDS_INPUT(`NO_CLUE`)이다. 응답의 `query`는 `null`이거나 1~100자다(D23).
  - `mode=ai`를 받았는데 LLM이 꺼져 있으면 공유 항목을 바꾸지 않고 422 `AI_NO_RESULT`다(D25).
  - 재검색의 외부 장애는 503 `EXTERNAL_UNAVAILABLE`이고 상태를 바꾸지 않는다. 확정·버린 항목은 409 `INVALID_STATE`다.

#### S-07 장소 확정과 중복 통합

- 목표: 고른 장소를 확인해 후보를 만들거나 기존 후보에 출처를 더한다.
- 요구사항: FR-005, FR-011, FR-012, TC-03, TC-08, TC-09
- 파일: `services/candidate_service.py`, `repositories/candidate_repo.py`, `api/shares.py`, `server/tests/test_confirm.py`
- 의존: S-06
- 착수 전: D33의 저장 필드·출처 조건을 확정하고 설계서 13.2, D14, `api.md` 7.15를 함께 갱신한다. 실제 Kakao 응답 저장은 이용 권한 또는 독립 데이터 출처를 확보한 범위로 한정한다.
- 키·기기: 없음
- 수용 기준
  - 두 사람이 같은 장소를 공유·확정하면 후보 1개, 출처 2개다(TC-03).
  - 범주 3개는 저장, 0개·4개·허용값 밖은 422 `INVALID_CATEGORY`다(TC-08). 이유 200자는 저장, 201자는 422 `INVALID_INPUT`이다(TC-09).
  - 검색 결과에 없는 장소는 422 `PLACE_NOT_FOUND`, NEEDS_CONFIRMATION이 아니면 409 `INVALID_STATE`다.
  - 같은 장소를 동시에 확정해 유니크 충돌이 나도 후보는 하나이고 두 출처가 모두 남는다.
  - 링크 없이 100자 장소명으로 저장 → 해석 → 확정이 끝까지 된다(D23).

#### A-04 공유 수신 기술 검증

- 목표: 공유 메뉴 수신 방식을 실기기에서 검증하고 라이브러리를 정한다(설계서 R3, 10주차 첫 2일).
- 요구사항: FR-001, R3
- 파일: `app.json`(config plugin, 번들 ID), `package.json`, 검증 기록
- 의존: P0
- 키·기기: iOS·Android 실기기 개발 빌드. iOS 공유 확장은 Apple 개발자 계정 설정이 필요할 수 있다.
- 키·기기 없이 검증: Android 에뮬레이터에서 `adb shell am start -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "…"`로 공유를 흉내 낸다. iOS 시뮬레이터에서는 Safari 공유 시트로 링크를 보낸다.
- 수용 기준
  - expo-sharing(`useIncomingShare`)과 expo-share-intent를 비교해 하나를 고르고 decisions.md에 기록한다.
  - 인스타그램, 네이버 블로그, 지도 앱(카카오맵 또는 네이버 지도)에서 공유한 링크·텍스트를 받는다. 받은 텍스트 예시를 R-03 테스트 자료로 남긴다(개인 정보는 지운다).
  - 실패한 플랫폼이 있으면 설계서 R3의 대응(Android 우선 시연, iOS는 붙여넣기 경로)을 기록한다.

#### A-05 붙여넣기 등록과 임시 보관함

- 목표: 링크 붙여넣기·장소명 입력으로 공유 항목을 저장하고, 저장 전 데이터를 잃지 않게 한다.
- 요구사항: FR-002, NFR-002, US-01, TC-11, 15(데이터 오류)
- 파일: `src/app/share.tsx`, `src/share/outbox.ts`
- 의존: A-01
- 키·기기: 없음
- 수용 기준
  - 붙여넣은 링크와 입력한 장소명이 저장 요청이 된다. `INVALID_URL`이면 장소명 검색을 안내한다.
  - 서버 저장이 끝날 때까지 기기에 보관하고, 네트워크가 돌아오면 다시 보낸다. 앱을 다시 켜도 남아 있다.
  - 보관함 항목마다 `client_request_id`를 한 번 만들고 재전송에도 같은 값을 보낸다. 응답을 잃고 다시 보낸 요청이 같은 값인지 테스트한다(D22).
  - 저장 완료를 표시하고 S6(장소 확인)으로 이어진다. 응답 항목이 CONFIRMED면 "이미 후보에 있어요"와 함께 후보 상세(S8)로 안내한다. 두 경우를 모킹한 API로 테스트한다.

#### A-06 공유 메뉴 수신

- 목표: 공유 메뉴로 받은 데이터를 S5 공유 받기 화면으로 연결한다.
- 요구사항: FR-001, NFR-003, US-01
- 파일: `src/share/incoming.ts`, `src/app/share.tsx`
- 의존: A-04, A-05
- 키·기기: 실기기 또는 에뮬레이터 개발 빌드
- 키·기기 없이 검증: 수신 모듈을 모킹해 S5에 받은 링크·텍스트가 표시되는지 Jest로 확인한다.
- 수용 기준
  - 받은 링크·텍스트로 여행방을 골라 저장한다(여행방 선택 → 장소 확인 → 저장의 3단계, NFR-003).
  - 여행방이 없으면 같은 흐름에서 새 여행방을 만든다.
  - 링크 없이 텍스트만 오면 "링크를 찾지 못했어요"와 장소명 검색을 보여 준다.

#### A-07 장소 확인 화면

- 목표: S6에서 해석 결과를 보여 주고 장소를 확정한다. 미확인 목록에서 다시 시도한다.
- 요구사항: FR-003~FR-006, FR-011, FR-012, NFR-003, US-02
- 파일: `src/app/shares/[shareId].tsx`, `src/app/trips/[tripId]/unresolved.tsx`, `src/resolve/`
- 의존: A-01
- 키·기기: 없음
- 수용 기준
  - 진행 표시, 단서, 결과 최대 5개(장소명·주소·범주)를 보여 준다.
  - 검색어 고치기, 나중에, 장소 선택 → 범주(1~3개)·추천 이유 → 저장 흐름이 있다. 확정 요청에는 ResolveResult의 `query`를 보낸다.
  - 병합 응답(`merged: true`)이면 "이미 후보에 있어요. 출처를 추가했어요"를 보여 준다.
  - 미확인 목록은 확정 전 상태 전체를 보여 주고(D18), 항목을 누르면 S6에서 다시 시도한다.

### M3 의사 표시와 확정

#### S-08 후보 목록·상세·수정

- 목표: 후보를 범주별로 거르고 정렬해 보여 주고, 상세와 수정을 제공한다.
- 요구사항: FR-010, FR-011, FR-012, FR-016, TC-08, TC-09
- 파일: `api/candidates.py`, `services/candidate_service.py`, `repositories/candidate_repo.py`, `server/tests/test_candidates.py`
- 의존: S-07
- 키·기기: 없음
- 수용 기준
  - 후보 요약(CandidateSummary) 조립과 의사 집계(VoteCounts, MyVote) 함수가 있고, S-09~S-11은 이 함수를 가져다 쓴다.
  - 범주 필터와 두 정렬(api.md 9장)의 조합 테스트가 있다.
  - 상세에 출처 목록, 사유별 인원, 작성자 없는 메모가 있다(D16).
  - 수정의 경계값(TC-08, TC-09), `reason: null` 지우기, 범주만 보낼 때 기존 추천 이유가 남는지 테스트가 있다.
  - 범주를 바꾼 후보가 후보 목록의 범주 필터에서 새 범주로 나오는지 테스트가 있다.

#### S-09 의사 표시

- 목표: 후보마다 의사를 저장하고 바꾼다.
- 요구사항: FR-015, FR-016, FR-018, US-04, TC-14, TC-15
- 파일: `api/votes.py`, `services/vote_service.py`, `repositories/vote_repo.py`, `server/tests/test_votes.py`
- 의존: S-08
- 키·기기: 없음
- 수용 기준
  - 같은 사용자가 다시 보내면 의사가 바뀌고 개수는 그대로다.
  - 어려워요 + 사유 없음은 422 `HARD_REASON_REQUIRED`다(TC-14). 메모 100자 초과, HARD가 아닌데 사유나 메모에 값이 있는 요청은 422 `INVALID_INPUT`이다. 생략이나 `null`은 허용한다.
  - 확정된 후보는 409 `CANDIDATE_LOCKED`다(TC-15).

#### S-10 집계 결과

- 목표: 의사 표시를 집계해 묶음으로 나누고 참여 현황을 보여 준다.
- 요구사항: FR-017, TC-04~TC-07, TC-21
- 파일: `services/decision_service.py`, `api/results.py`, `server/tests/test_decision_service.py`
- 의존: S-08
- 키·기기: 없음
- 수용 기준
  - TC-04(가고 싶어요 2·상관없어요 1 → 합의 가능), TC-05(동점 정렬), TC-06(전원 상관없어요 → 관심 낮음), TC-07(어려워요 1 → 조율 필요와 사유), TC-21(4명 중 1명만 투표 → 합의 가능, 미투표 3) 테스트가 있다.
  - 집계 함수는 DB 없이 단위 테스트할 수 있다.

#### S-11 방장 확정

- 목표: 방장이 후보를 확정·확정 취소하고 범주별 확정 목록을 보여 준다.
- 요구사항: FR-018, NFR-005, TC-15, TC-16
- 파일: `api/decisions.py`, `services/decision_service.py`, `server/tests/test_decisions.py`
- 의존: S-10(같은 서비스 파일)
- 키·기기: 없음
- 수용 기준
  - 일행의 확정 시도는 403 `HOST_ONLY`다(TC-16).
  - 확정하면 의사 표시가 잠기고(TC-15와 함께 확인), 확정 취소하면 풀린다.
  - 확정 목록은 첫 범주로 묶인다(D17).

#### A-08 후보 목록 화면

- 목표: S7 후보 목록을 만든다.
- 요구사항: FR-010
- 파일: `src/app/trips/[tripId]/index.tsx`, `src/candidate-list/`
- 의존: A-01
- 키·기기: 없음
- 수용 기준
  - 범주 탭 7종과 전체, 투표순·등록순 정렬, 후보 카드의 의사 표시 현황과 미투표 인원, 확정 표시를 모킹한 API로 테스트한다.

#### A-09 후보 상세·의사 표시 화면

- 목표: S8에서 후보 정보를 보고 의사를 표시한다.
- 요구사항: FR-011, FR-012, FR-015, FR-016, NFR-007, US-04, TC-14, TC-15
- 파일: `src/app/candidates/[candidateId].tsx`, `src/candidate-detail/`
- 의존: A-01
- 키·기기: 없음
- 수용 기준
  - 장소 정보, 출처 링크, 범주, 추천 이유를 보여 준다.
  - 범주(1~3개)와 추천 이유를 고칠 수 있다. 0개나 4개면 저장하지 않는다. 범주만 고치면 요청 본문에 `categories`만 들어가는지 모킹한 API로 테스트한다(FR-011, D24).
  - 의사 표시 현황(가고 싶어요·상관없어요·어려워요·미투표 인원)과 '어려워요' 사유별 인원·메모를 작성자 없이 보여 준다(D16).
  - 세 버튼 중 하나를 고르고 바꿀 수 있다. 어려워요는 사유를 고르기 전에는 저장하지 않는다.
  - 메모 입력란에 "건강 정보 등 민감한 내용은 적지 마세요"를 안내한다.
  - 확정된 후보는 의사 표시를 잠금으로 보여 준다.

#### A-10 결과·확정 목록 화면

- 목표: S9 결과와 S10 확정 목록을 만든다.
- 요구사항: FR-017, FR-018, US-05, TC-21
- 파일: `src/app/trips/[tripId]/results.tsx`, `src/app/trips/[tripId]/decisions.tsx`, `src/results/`
- 의존: A-01
- 키·기기: 없음
- 수용 기준
  - 합의 가능 → 조율 필요 → 관심 낮음(접힘) 순서로 보여 주고, 조율 필요에는 어려워요 인원·사유를 보여 준다.
  - 모든 후보에 미투표 인원을 보여 준다.
  - 확정·확정 취소 버튼은 방장에게만 보이고, 어려워요나 미투표자가 있는 후보를 확정하면 확인 대화상자를 띄운다.
  - 확정 목록은 범주별로 묶고 원문 링크를 연다.

### M4 품질 검증

#### Q-01 호출 제한과 캐시

- 목표: 외부 API 비용과 남용을 막는다.
- 요구사항: NFR-007, NFR-008, 16.3
- 파일: `core/rate_limit.py`, `adapters/cache.py`, `api/shares.py`, `server/tests/test_rate_limit.py`, 루트 `README.md`(호출 수 세는 방법)
- 의존: S-07(`api/shares.py`를 같이 고치므로)
- 키·기기: 없음
- 수용 기준
  - 해석·재검색·확정 요청을 합쳐 사용자당 분당 20회를 넘으면 429 `RATE_LIMITED`와 `Retry-After`이고, 공유 항목의 상태는 그대로다(D26). 스크린샷 요청은 X-02가 같은 제한을 적용한다.
  - 같은 정규화 링크의 조회 결과와 같은 검색어·지역의 검색 결과를 24시간 캐시한다. 캐시 기간은 R-04에서 확인한 제공자 조건을 따른다.
  - 링크 캐시에는 제목, 단서, 카카오맵 링크의 장소 ID만 두고 설명(og:description) 원문은 두지 않는다. 조회에 실패한 결과는 캐시하지 않는다(NFR-007, D26).
  - 장소 검색과 링크 조회를 할 때마다 제공자, 호출 종류, 결과(성공, 실패, 캐시 적중)를 로그 한 줄로 남긴다. 검색어와 공유 텍스트 원문은 남기지 않는다. 이 로그로 제공자별 하루 호출 수를 세는 방법을 README에 적는다(NFR-008 호출 로그 집계, D26).

#### Q-02 API 통합·권한 테스트

- 목표: Must 흐름 전체와 권한 규칙을 API 수준에서 확인한다.
- 요구사항: NFR-005, 18.1(통합), 18.2
- 파일: `server/tests/test_flow.py`, `server/tests/test_permissions.py`, `docs/test-matrix.md`
- 의존: S-04, S-09, S-11
- 키·기기: 없음(외부 API fake)
- 수용 기준
  - 공유 → 해석 → 확정 → 의사 표시 → 결과 → 방장 확정 흐름이 한 테스트로 돈다.
  - 엔드포인트마다 토큰 없음 401, 비멤버 403, 방장 전용 기능의 일행 403을 표로 확인한다.
  - TC-01~TC-21과 테스트 함수의 대응표가 있다. Should인 TC-19의 행은 X-01과 나눠 채운다(3.3).

#### Q-03 링크 테스트 세트 측정

- 목표: 장소 자동 매칭률과 응답 시간을 실제 링크로 잰다(설계서 2.5 성공 기준).
- 요구사항: 2.5, NFR-001, 18.1(정확도 평가)
- 파일: `server/scripts/measure_links.py`, `docs/link-measurement.md`(측정 결과)
- 의존: S-06
- 키·기기: Kakao 키와 네트워크가 필요하다.
- 키·기기 없이 검증: fake 장소 검색으로 스크립트가 끝까지 도는지만 확인한다. 실제 측정값은 키가 준비된 뒤 기록한다.
- 상태: 실측은 하지 않고 미측정으로 기록했다. 기능 목록의 Q-03 체크는 측정 스크립트를 뜻한다([D53](decisions.md#d53-링크-테스트-세트-미측정)).
- 수용 기준
  - 링크 30건(지도 앱 5, 블로그 10, 인스타그램 15)으로 출처별 상위 5개 안 정답 비율과, 공유 저장·기본 해석의 응답 시간 95번째 백분위수를 낸다. 목표는 저장 2초, 해석 5초다(NFR-001).
  - 링크 목록에는 개인 계정이 드러나지 않는 공개 게시물만 쓴다.

#### Q-04 실기기 E2E

- 목표: 실제 앱과 서버로 4인 여행방 시나리오를 끝까지 확인한다.
- 요구사항: 18.1(E2E), NFR-003, 2.5(파일럿 준비), 16.3·R5(플랫폼 정책 재확인)
- 파일: `docs/e2e.md`(체크리스트와 실행 기록)
- 의존: M1~M3 전체, O-01, Q-02
- 키·기기: 실기기 2대 이상, Kakao 키
- 키·기기 없이 검증: 시뮬레이터·에뮬레이터 2대로 공유 메뉴를 뺀 흐름을 먼저 확인한다.
- 수용 기준
  - 여행방 생성 → 초대 → 참여 → 공유 → 장소 확인 → 의사 표시 → 결과 → 확정 체크리스트를 모두 통과한다.
  - 공유 시작부터 후보 저장까지 3단계 이내임을 기록한다(NFR-003).
  - O-01의 공개 HTTPS 주소로 만든 초대 링크를 실기기에서 열어 참여한다.
  - 외부 플랫폼(인스타그램, 네이버, 카카오)의 약관·정책을 다시 확인하고, 바뀐 점과 대응을 `docs/e2e.md`에 기록한다(설계서 16.3, R5).

#### Q-05 비밀 정보 검사

- 목표: 공개 저장소와 앱 번들에 비밀값이 들어가지 않게 자동으로 막는다.
- 요구사항: NFR-004
- 파일: `.github/workflows/ci.yml`, `app/scripts/check-bundle-secrets.*`
- 의존: S-01(`ci.yml`을 같이 고치므로)
- 키·기기: 없음
- 수용 기준
  - CI가 PR마다 비밀 정보 검사 도구를 돌리고, 걸리면 실패한다.
  - 앱 번들 문자열에 외부 API 키 형식이 없는지 검사한다.
  - GitHub 저장소의 비밀 정보 검사(secret scanning) 설정 상태를 확인해 기록한다.

### M5 확장(Should)

범위 제외([D52](decisions.md#d52-확장m5-범위-제외)). 아래 상세는 다시 시작할 때를 위해 남긴다.

#### X-01 AI로 다시 찾기

- 목표: 규칙으로 찾지 못한 단서를 LLM 구조화 출력으로 다시 찾는다.
- 요구사항: FR-007, NFR-001(8초), TC-19, 16.2
- 파일: `adapters/llm_clue.py`, `resolver/clue_extractor.py`, `services/resolve_service.py`, `core/config.py`, `server/.env.example`, `docs/test-matrix.md`
- 의존: S-06. Must(M3)가 끝난 뒤 시작한다(설계서 R7). 이하 X 단위도 같다.
- 키·기기: 실제 호출에는 `ANTHROPIC_API_KEY`가 필요하다(`CLUE_LLM_PROVIDER=anthropic`).
- 키·기기 없이 검증: fake LLM이 올바른 JSON, 스키마가 깨진 JSON, 거부, 시간 초과, 빈 단서를 돌려주게 해 실패 경로를 테스트한다.
- 수용 기준
  - LLM 단서로 결과를 찾으면 200 NEEDS_CONFIRMATION이고 공유 항목에 LLM 단서가 저장된다.
  - 스키마 불일치·거부·8초 초과·빈 단서·결과 없음이면 422 `AI_NO_RESULT`이고 공유 항목의 상태·단서·`fail_reason`이 그대로다. 규칙 기반 결과가 NEEDS_CONFIRMATION인 항목과 NEEDS_INPUT인 항목에서 모두 확인한다(TC-19, D25).
  - TC-19 테스트를 `docs/test-matrix.md`에 적는다(3.3).
  - LLM에는 단서 추출에 필요한 텍스트만 보내고 닉네임·토큰은 보내지 않는다.
  - 링크 설명은 캐시에 없으므로 필요하면 링크를 다시 조회한다. LLM 호출은 Q-01의 호출 로그 형식으로 남긴다(D26).
  - 비정형 캡션 세트로 규칙 기반과 정확도를 비교한 표를 남긴다(키가 있을 때).
  - 사용할 LLM 모델과 호출 비용을 decisions.md에 기록한다. 호출량과 비용은 키가 있을 때 측정한다(설계서 9.4, 미결 항목).

#### X-02 스크린샷 글자 인식

- 목표: 장소명이 보이는 스크린샷에서 단서를 찾는다.
- 요구사항: FR-008, NFR-008, US-06, 16.2
- 파일: `api/screenshots.py`, `services/screenshot_service.py`, `adapters/vision_ocr.py`, `core/config.py`, `server/.env.example`, `server/tests/test_screenshots.py`. `resolve_service.py`는 고치지 않고 공개 함수만 쓴다(X-01과 동시 진행).
- 의존: S-06, Q-01(호출 제한)
- 키·기기: 실제 인식에는 Google Cloud Vision 자격 증명이 필요하다(`OCR_PROVIDER=google`).
- 키·기기 없이 검증: fake OCR이 고정 텍스트, 빈 텍스트, 시간 초과를 돌려주게 해 업로드 → 단서 → 검색 흐름과 실패 경로를 테스트한다.
- 수용 기준
  - JPG·PNG 10MB 이하만 받고, 그 밖에는 422 `INVALID_IMAGE`다.
  - 원본 이미지와 인식한 글자를 디스크나 DB에 저장하지 않는다. 공유 항목에는 단서만 남는다.
  - 글자 없음은 201 NEEDS_INPUT(`NO_CLUE`)이고 공유 항목이 생긴다. 인식 장애는 503 `EXTERNAL_UNAVAILABLE`이고 공유 항목이 생기지 않는다. 단서는 있는데 장소 검색이 실패하면 201 NEEDS_INPUT(`EXTERNAL_TIMEOUT`)이고 단서가 남는다(D27).
  - Q-01의 호출 제한을 스크린샷 요청에도 적용한다. 넘으면 429 `RATE_LIMITED`다.
  - 글자 인식 호출은 Q-01의 호출 로그 형식으로 남긴다(D26).

#### X-03 후보 의견

- 목표: 후보마다 의견을 남기고 본다.
- 요구사항: FR-019
- 파일: `repositories/models.py`(Comment), 새 마이그레이션, `api/comments.py`, `services/comment_service.py`, `server/tests/test_comments.py`
- 의존: S-07
- 키·기기: 없음
- 수용 기준
  - 본문 1~300자 경계값, 비멤버 403, 작성순 목록 테스트가 있다.

#### X-04 앱 AI로 다시 찾기·스크린샷

- 목표: S6에 'AI로 다시 찾기', S5에 스크린샷 올리기를 붙인다.
- 요구사항: FR-007, FR-008, NFR-001(시간 초과 때 직접 검색 안내), US-06
- 파일: `src/app/shares/[shareId].tsx`, `src/app/share.tsx`, `src/resolve/`, `src/share/`
- 의존: A-06, A-07
- 키·기기: 없음(API 모킹)
- 수용 기준
  - AI 재해석 중에는 진행을 표시한다. 422 `AI_NO_RESULT`면 보던 결과를 그대로 두고 "AI도 찾지 못했어요. 직접 검색해 주세요"와 검색어 입력을 안내한다(D25).
  - 스크린샷은 이미지 형식·용량 안내를 보여 준다. 503 `EXTERNAL_UNAVAILABLE`이면 같은 이미지를 다시 올리거나 장소명을 입력하게 안내하고, NEEDS_INPUT(`NO_CLUE`)이면 S6에서 직접 검색을 안내한다(D27).
  - 위 동작을 모킹한 API로 테스트한다.

#### X-05 앱 지도 보기·의견

- 목표: 후보 위치를 지도에서 보고, S8에서 의견을 쓴다.
- 요구사항: FR-013, FR-019, NFR-007, 16.2
- 파일: `src/app/trips/[tripId]/index.tsx`, `src/app/candidates/[candidateId].tsx`, `src/candidate-list/`, `src/candidate-detail/`
- 의존: A-08, A-09
- 키·기기: 지도 SDK를 쓰면 플랫폼에 따라 지도 키가 필요하다. 지도 앱(카카오맵 `place_url`)으로 연결하면 키가 필요 없다.
- 키·기기 없이 검증: 지도 컴포넌트를 모킹해 좌표 전달을 테스트하고, 키가 필요 없는 지도 앱 연결로 먼저 동작을 확인한다.
- 수용 기준
  - 지도 보기 방식을 decisions.md에 기록한다.
  - 좌표가 있는 후보의 지도 표시와 의견 작성·목록을 테스트한다.
  - 의견 입력란에 "건강 정보 등 민감한 내용은 적지 마세요"를 안내한다(NFR-007, 16.2).
