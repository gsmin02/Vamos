# 바모스 기능 목록

구현할 기능을 구현 순서대로 정리한 체크리스트다. 우아한테크코스 프리코스의 진행 방식을 따른다([decisions.md D2](decisions.md#d2-문서-방식)).

- 위에서 아래로 구현 순서다. 레인이 다른 작업 단위는 동시에 진행할 수 있다([plan.md](plan.md)).
- `###` 제목 하나가 작업 단위이자 PR 하나다. 항목 하나가 커밋 하나다.
- 커밋 메시지는 `type(scope): subject` 형식이다. type은 feat, fix, docs, style, refactor, test, chore 중 하나다.
- 항목을 구현하면 그 PR에서 체크한다.
- 괄호 안은 설계서([design.md](design.md))의 ID다. FR은 기능 요구사항, NFR은 비기능 요구사항, US는 User Story, TC는 테스트 케이스다. 숫자만 있으면 설계서 절 번호다.
- `예외:`로 시작하는 항목은 오류·경계 처리다. 오류 코드와 응답 형식은 [api.md](api.md)를 따른다.

## M0 기반 준비

### P0 저장소·문서·개발 골격 `repo`

- [x] 구현할 기능 목록 정리 — `docs/README.md`
- [x] 결정 기록 — `docs/decisions.md`
- [x] 공개 저장소 제외 규칙: 발표 산출물, 강의 자료, 비밀값, 빌드 산출물 — `.gitignore` (NFR-004)
- [x] 개인 정보를 뺀 공개용 설계서 — `docs/design.md`
- [x] PR 템플릿 — `.github/pull_request_template.md`
- [x] API 계약 확정 — `docs/api.md` (FR-001~FR-019)
- [x] 개발 계획: 마일스톤, 작업 단위, 병렬 레인 — `docs/plan.md`
- [x] 서버 골격: FastAPI, Python 3.12, uv, ruff, mypy, pytest, `GET /health` 테스트 (NFR-004, NFR-009)
- [x] 앱 골격: Expo SDK 58, Expo Router, TypeScript, ESLint, Prettier, Jest, 첫 화면 렌더 테스트
- [x] 개발용 PostgreSQL — `docker-compose.yml`
- [x] CI: PR마다 server 린트·포맷·타입·테스트, app 타입·린트·포맷·테스트 — `.github/workflows/ci.yml`
- [x] 프로젝트 소개와 실행 방법 — `README.md` (NFR-009)

## M1 여행방과 참여

### S-01 DB 기반과 데이터 모델 `server`

- [x] SQLAlchemy 연결과 세션, 설정의 `DATABASE_URL` 사용 (NFR-009)
- [x] 데이터 모델: User, Trip, TripMember, SharedItem, Place, Candidate, Vote (13.2)
- [x] 예외: 유니크·검사 제약 — Place(provider, provider_place_id), Candidate(trip_id, place_id), Vote(candidate_id, user_id), TripMember(trip_id, nickname), SharedItem(trip_id, client_request_id), 버리지 않은 SharedItem(trip_id, normalized_url), Vote의 HARD와 hard_reason (FR-012, FR-014, FR-015, FR-016, NFR-002)
- [x] Alembic 초기 마이그레이션, SQLite와 PostgreSQL에 모두 적용, DB 드라이버와 마이그레이션 방식 결정 기록
- [x] 테스트 DB 픽스처와 CI의 PostgreSQL 테스트 작업

### S-02 공통 오류 형식과 기기 인증 `server`

- [x] 오류 응답 형식과 오류 코드 전체 정의 (api.md 3장)
- [x] 요청 검증 실패를 422 `INVALID_INPUT`으로 변환, 문제 필드를 `field`에 담기 (16.1 입력 검증)
- [x] 오류 로그는 코드 중심으로 남기고 토큰·공유 텍스트 원문은 기록하지 않음 (16.1 로그)
- [x] 기기 등록: 256비트 토큰 발급, 해시만 저장 — `POST /v1/devices` (FR-014, NFR-007)
- [x] 인증: `Authorization: Bearer` 토큰으로 사용자 확인 (NFR-005)
- [x] 예외: 토큰 없음·무효 401 `UNAUTHORIZED` (NFR-005)

### S-03 여행방 생성·조회 `server`

- [x] 지역 목록(주요 시·도와 관광 도시, 검색용 사각 범위) — `GET /v1/regions` (FR-009, FR-004)
- [x] 여행방 생성, 생성자를 방장으로 등록, 초대 토큰 발급(128비트 이상, 해시 저장, 30일) — `POST /v1/trips` (FR-009, FR-014)
- [x] 예외: 이름·지역명 1~30자, 없는 지역 코드, 종료일 < 시작일, 닉네임 2~12자 위반 시 422 `INVALID_INPUT` (FR-009, TC-10)
- [x] 내 여행방 목록(멤버 수, 후보 수, 미확인 수) — `GET /v1/trips` (FR-009, FR-006)
- [x] 여행방 상세(멤버, 후보 수, 미확인 수) — `GET /v1/trips/{trip_id}` (FR-010)
- [x] 예외: 없는 여행방 404 `NOT_FOUND`, 비멤버 403 `NOT_A_MEMBER` (NFR-005, TC-17)

### S-04 초대와 참여 `server`

- [x] 초대 링크 재발급, 이전 링크 무효, 링크 주소는 `PUBLIC_BASE_URL` 뒤에 `/i/{token}` — `POST /v1/trips/{trip_id}/invite` (FR-014)
- [x] 예외: 방장이 아니면 403 `HOST_ONLY` (NFR-005)
- [x] 닉네임으로 참여, 이미 멤버면 그대로 응답 — `POST /v1/invites/{invite_token}/join` (FR-014, US-03)
- [x] 예외: 만료·재발급·없는 토큰 410 `INVITE_EXPIRED` (FR-014, TC-20)
- [x] 예외: 닉네임 1자·13자 422 `INVALID_INPUT`, 여행방 안 중복 409 `NICKNAME_TAKEN` (FR-014, TC-10)
- [x] 초대 안내 페이지: 앱 열기(`vamos://join/{token}`)와 설치 안내 — `GET /i/{invite_token}` (FR-014)
- [x] 예외: 초대 토큰이 든 경로는 접근 로그에서 토큰 자리를 가림, 성공·만료 요청 모두 (16.1 로그)

### A-01 앱 기반 `app`

- [x] API 기본 주소 환경 변수 `EXPO_PUBLIC_API_BASE_URL`과 `app/.env.example` (NFR-004)
- [x] API 타입과 클라이언트: api.md의 JSON 응답 엔드포인트, 오류 형식 해석, PATCH의 생략과 `null` 구분. `GET /i/{invite_token}`의 응답은 브라우저가 여는 HTML 페이지다.
- [x] 첫 실행 때 기기 등록, 토큰은 기기 보안 저장소에 보관 (FR-014, 16.1)
- [x] 예외: 401이면 토큰을 지우고 다시 등록 (12.4)
- [x] 오류 코드별 안내 문구 (12.4, 15)

### A-02 여행방 화면 `app`

- [x] S2 여행방 목록: 카드, 새 여행방 버튼, 미확인 배지 (FR-009, FR-006)
- [x] S3 여행방 만들기: 이름, 지역 선택, 날짜(선택), 내 닉네임 (FR-009)
- [x] 예외: 입력 규칙 위반 표시(이름 1~30자, 닉네임 2~12자, 종료일 ≥ 시작일) (FR-009)
- [x] S4 초대 공유: 링크 복사, 공유 시트, 재발급(방장) (FR-014, US-03)

### A-03 초대 참여 `app`

- [x] 초대 딥링크 `vamos://join/{token}` 처리와 S1 닉네임 입력 (FR-014, US-03)
- [x] 예외: 만료 초대 "만료된 초대예요", 닉네임 길이·중복 안내 (TC-10, TC-20)
- [x] 참여 후 여행방 화면으로 이동 (14.3 초대 흐름)

### O-01 개발용 HTTPS 주소 `server`

- [x] 실기기가 접속할 개발용 HTTPS 주소, `PUBLIC_BASE_URL` 설정과 실행 방법 문서화 (9.4 배포, 17.1)
- [x] 예외: 터널·프록시 요청 로그에 초대 토큰을 남기지 않음 (16.1 로그)

## M2 공유 수집과 장소 확정

### R-01 출처 판별과 링크 정규화 `server`

- [x] 공유 텍스트에서 첫 http/https 링크 추출 (FR-001, FR-002)
- [x] 출처 판별: INSTAGRAM, NAVER_BLOG, NAVER_MAP, KAKAO_MAP, OTHER (FR-003)
- [x] 링크 정규화: 추적 파라미터 제거, 캐시 키 (13.2 normalized_url)
- [x] 예외: http/https가 아니거나 2048자를 넘는 링크 거부 (TC-11, 16.1)

### R-02 안전한 링크 메타데이터 조회 `server`

- [x] 공개 메타데이터(og:title, og:description, title)만 읽고 설명은 저장하지 않음 (FR-003, NFR-007)
- [x] 예외: 사설·내부 주소 차단(처음 주소, 리다이렉트마다, DNS 해석 결과), 해석한 IP로만 연결 (NFR-006, TC-18)
- [x] 예외: 리다이렉트 3회, 응답 1MB, 3초 제한을 넘으면 실패 처리 (NFR-006, TC-12)

### R-03 규칙 기반 단서 추출 `server`

- [x] 단서 규칙: 📍 뒤 문구, 따옴표 안 상호, "상호 + ○○점", 해시태그, 지역명 (FR-003, TC-02)
- [x] 지도 앱 공유 텍스트(카카오맵·네이버 지도)에서 장소명·주소 추출 (FR-003, 10.2)
- [x] 예외: 단서가 없으면 빈 목록 (FR-006)

### R-04 장소 검색 어댑터와 범주 추천 `server`

- [x] 장소 검색 인터페이스 `PlaceSearchProvider`와 fake 구현 (FR-004, NFR-009)
- [x] Kakao Local 키워드 검색: 최대 5개, 여행 지역 사각 범위 또는 지역명 검색어 (FR-004, TC-01)
- [x] 예외: 시간 초과·429·5xx는 1회 재시도 후 실패 처리 (NFR-008, TC-13)
- [x] 카카오 그룹 코드로 범주 추천 (FR-011, 13.3)
- [x] 환경 변수로 구현 선택(`PLACE_SEARCH_PROVIDER`), kakao인데 키가 없으면 기동 실패 (NFR-004)
- [x] Kakao Local 쿼터와 캐시 허용 조건 확인, 결정 기록 (NFR-008)

### S-05 공유 항목 저장 `server`

- [x] 공유 항목 저장: 외부 호출 없이 RECEIVED로 저장 — `POST /v1/trips/{trip_id}/shares` (FR-001, FR-002, NFR-001, NFR-002)
- [x] 예외: `url`이 링크가 아니면 400 `INVALID_URL`, 빈 공유·텍스트 2000자 초과는 422 `INVALID_INPUT` (TC-11)
- [x] 재전송: 같은 `client_request_id`면 처음 만든 항목을 돌려줌 (NFR-002)
- [x] 같은 링크를 다시 공유하면 기존 항목을 돌려줌(`duplicate: true`), 동시에 처음 저장해도 하나만 남김 (15 데이터 오류)
- [x] 공유 항목 목록과 상태 필터 — `GET /v1/trips/{trip_id}/shares` (FR-006)
- [x] 공유 항목 버리기 — `POST /v1/shares/{share_id}/discard` (FR-006)
- [x] 예외: 확정된 항목을 버리면 409 `INVALID_STATE` (10.4)

### S-06 기본 해석과 재검색 `server`

- [x] 기본 해석: 출처 판별 → 메타데이터 → 단서 → 지역 범위 검색, 결과 최대 5개 — `POST /v1/shares/{share_id}/resolve` (FR-003, FR-004)
- [x] 카카오맵 링크는 장소 ID가 같은 결과를 1순위로 (TC-01, 10.2)
- [x] 검색어 규칙: 1~100자, 링크 없는 100자 이하 텍스트는 그대로, 넘으면 단서로 만듦 (FR-002, FR-005)
- [x] 메타데이터를 얻지 못해도 공유 텍스트에 단서가 있으면 검색을 이어 감 (FR-003, 15 API 오류)
- [x] 예외: 단서·결과 없음, 메타데이터 실패에 텍스트 단서도 없음, 외부 시간 초과는 오류가 아니라 NEEDS_INPUT과 `fail_reason`으로 응답 (FR-006, NFR-002, TC-12, TC-13, TC-18)
- [x] 해석 시간 예산 5초, 넘으면 NEEDS_INPUT (NFR-001)
- [x] 예외: LLM이 없을 때 `mode=ai`는 공유 항목을 바꾸지 않고 422 `AI_NO_RESULT` (FR-007)
- [x] 검색어를 고쳐 다시 검색 — `POST /v1/shares/{share_id}/search` (FR-005)
- [x] 예외: 재검색 중 외부 장애 503 `EXTERNAL_UNAVAILABLE`, 확정·버린 항목은 409 `INVALID_STATE` (12.4, 10.4)

### S-07 장소 확정과 중복 통합 `server`

- [x] 장소 확정: 서버가 검색 결과에서 장소를 다시 확인해 Place 저장 → 후보 생성 — `POST /v1/shares/{share_id}/confirm` (FR-005, FR-011)
- [x] 같은 장소면 기존 후보에 출처 추가(`merged: true`), 동시 확정의 유니크 충돌은 병합으로 처리 (FR-012, TC-03)
- [x] 범주 기본값은 추천 범주 (FR-011, 13.3)
- [x] 예외: 범주 0개·4개·허용값 밖 422 `INVALID_CATEGORY`, 추천 이유 201자 422 `INVALID_INPUT` (TC-08, TC-09)
- [x] 예외: 검색 결과에 없는 장소 422 `PLACE_NOT_FOUND`, 확인 대기 상태가 아니면 409 `INVALID_STATE` (FR-005, 10.4)

### A-04 공유 수신 기술 검증 `app`

- [x] expo-sharing과 expo-share-intent를 비교해 expo-sharing을 선택하고, 검증 결과와 실패 시 대응을 결정 기록에 남김 (FR-001, R3)
- [ ] iOS·Android 실기기에서 출처 3종 수신을 확인하고 R-03용 공유 텍스트 예시 수집 (FR-001, Q-04에서 확인)

iOS 26.5 시뮬레이터에서 Safari URL 1건을 받았다. 실기기와 Android SDK가 없어 Android는 생성된 매니페스트까지 확인했고, 두 플랫폼의 출처 앱 수신과 텍스트 예시 수집은 Q-04로 넘긴다.

### A-05 붙여넣기 등록과 임시 보관함 `app`

- [x] 링크 붙여넣기·장소명 입력으로 공유 항목 저장 (FR-002)
- [x] 예외: 링크가 아니면 장소명 검색 안내 (TC-11, US-01)
- [x] 임시 보관함: 서버 저장이 끝날 때까지 기기에 보관하고 연결되면 같은 `client_request_id`로 다시 보냄 (NFR-002)
- [x] 저장 완료 표시 (US-01)
- [x] 예외: 이미 후보가 된 링크는 "이미 후보에 있어요"와 후보 상세로 안내 (15 데이터 오류)

### A-06 공유 메뉴 수신 `app`

- [x] 공유 메뉴로 받은 링크·텍스트를 S5 공유 받기로 연결, 여행방을 골라 저장 (FR-001, NFR-003, US-01)
- [x] 여행방이 없으면 같은 흐름에서 새 여행방 만들기 (US-01)
- [x] 예외: 링크 없이 텍스트만 오면 "링크를 찾지 못했어요"와 장소명 검색 (US-01)

### A-07 장소 확인 화면 `app`

- [x] S6: 해석 진행 표시, 단서, 검색 결과 최대 5개(장소명·주소·범주) (FR-003, FR-004, US-02)
- [x] 검색어 고치기, 나중에(미확인으로 남김) (FR-005, FR-006)
- [x] 장소 선택 → 범주·추천 이유 → 저장, 병합이면 "이미 후보에 있어요. 출처를 추가했어요" (FR-011, FR-012, US-02)
- [x] 미확인 목록과 다시 시도 (FR-006, 14.3 실패 흐름)
- [x] 예외: 실패하면 다음 행동(다시 검색, 나중에) 안내 (NFR-003)

## M3 의사 표시와 확정

### S-08 후보 목록·상세·수정 `server`

- [x] 후보 목록: 범주 필터, 투표순·등록순 정렬, 투표 현황과 내 의사 — `GET /v1/trips/{trip_id}/candidates` (FR-010)
- [x] 후보 상세: 장소, 출처 링크 목록, 추천 이유, 의사 집계, 어려워요 사유·메모(작성자 없이) — `GET /v1/candidates/{candidate_id}` (FR-012, FR-016)
- [x] 범주·추천 이유 수정: 보낸 필드만 바꾸고 `reason: null`이면 지움 — `PATCH /v1/candidates/{candidate_id}` (FR-011)
- [x] 예외: 범주 개수·허용값 422 `INVALID_CATEGORY`, 이유 201자 422 `INVALID_INPUT` (TC-08, TC-09)

### S-09 의사 표시 `server`

- [x] 의사 표시 저장·변경, 후보마다 한 사람 하나 — `PUT /v1/candidates/{candidate_id}/vote` (FR-015, US-04)
- [x] 예외: 어려워요에 사유 없음 422 `HARD_REASON_REQUIRED`, 메모 100자 초과 422 `INVALID_INPUT` (FR-016, TC-14)
- [x] 예외: 확정된 후보 409 `CANDIDATE_LOCKED` (FR-018, TC-15)

### S-10 집계 결과 `server`

- [x] 집계 규칙: 합의 가능·조율 필요·관심 낮음과 묶음 안 정렬 (FR-017, TC-04~TC-07)
- [x] 참여 현황: 의사를 밝힌 인원과 미투표 인원 (FR-017, TC-21)
- [x] 집계 결과 API — `GET /v1/trips/{trip_id}/results` (FR-017)

### S-11 방장 확정 `server`

- [x] 확정·확정 취소 — `POST·DELETE /v1/candidates/{candidate_id}/confirm` (FR-018)
- [x] 예외: 일행의 확정 시도 403 `HOST_ONLY` (TC-16, NFR-005)
- [x] 범주별 확정 목록 — `GET /v1/trips/{trip_id}/decisions` (FR-018)

### A-08 후보 목록 화면 `app`

- [x] S7: 범주 탭 7종, 정렬, 후보 카드(의사 표시 현황) (FR-010)

### A-09 후보 상세·의사 표시 화면 `app`

- [x] S8: 장소 정보, 출처 링크, 범주(1~3개)·추천 이유와 수정 (FR-011, FR-012)
- [x] 의사 표시 현황과 어려워요 사유별 인원·메모(작성자 없이) (FR-015, FR-016)
- [x] 3종 의사 표시와 언제든 변경 (FR-015, US-04)
- [x] 어려워요 사유 선택(필수)과 메모, 민감 정보 입력 자제 안내 (FR-016, NFR-007)
- [x] 예외: 사유 없이 저장하지 않음, 확정 후보는 잠금 표시 (TC-14, TC-15)

### A-10 결과·확정 목록 화면 `app`

- [x] S9: 묶음별 결과, 어려워요 인원·사유, 미투표 인원 (FR-017, US-05)
- [x] 확정·확정 취소는 방장에게만, 조율 필요·미투표 후보를 확정하면 확인 대화상자 (FR-018, TC-21)
- [x] S10: 범주별 확정 목록과 원문 링크 (FR-018)

## M4 품질 검증

### Q-01 호출 제한과 캐시 `server`

- [x] 해석·재검색·확정 요청을 합쳐 사용자당 분당 20회, 넘으면 429 `RATE_LIMITED`와 `Retry-After`, 공유 항목은 그대로 (NFR-008)
- [x] 같은 링크의 제목·단서와 같은 검색어 결과를 24시간 캐시, 설명 원문과 실패 결과는 캐시하지 않음 (NFR-007, NFR-008, 16.3)
- [x] 외부 API 호출 로그(제공자·종류·결과만, 검색어·공유 텍스트 제외)와 하루 호출 수 세는 방법 문서화 (NFR-008)

### Q-02 API 통합·권한 테스트 `server`

- [x] 공유 → 해석 → 확정 → 의사 표시 → 방장 확정 통합 테스트(외부 API는 fake) (18.1 통합)
- [x] 권한 표 테스트: 토큰 없음 401, 비멤버 403, 일행의 방장 기능 403 (NFR-005)
- [x] 테스트 케이스 TC-01~TC-21 대응표 `docs/test-matrix.md`, TC-19 행은 X-01과 나눠 채움 (18.2)

### Q-03 링크 테스트 세트 측정 `server`

- [x] 링크 30건(지도 앱 5, 블로그 10, 인스타그램 15)의 출처별 매칭률과 저장·해석 응답 시간 95번째 백분위수 측정 스크립트 (2.5, NFR-001)

체크한 항목은 측정 스크립트이고, 설계서 2.5의 매칭률 실측을 뜻하지 않는다. [link-measurement.md](link-measurement.md)의 30/30은 fake 장소 검색으로 돌린 합성 건식 실행(dry run)이라 실측이 아니다. 실제 Kakao 키와 공개 링크 30건이 없어 실측은 하지 않고 미측정으로 기록한다(오너 결정, 2026-12-08, [D53](decisions.md#d53-링크-테스트-세트-미측정)). `kko.to` 장소 ID 추출률과 `_SEARCH_POOL` 동시 부하 측정도 같다.

### Q-04 실기기 E2E `app`

- [ ] 4인 여행방 시나리오 체크리스트와 실행 기록(실기기 2대 이상), O-01 주소로 만든 초대 링크로 참여, 공유 후 저장 3단계 확인 (18.1 E2E, NFR-003)
- [x] 외부 플랫폼 약관·정책 재확인 기록 (16.3, R5)

iOS 26.5 시뮬레이터 2대와 API 일행 2명으로 공유 메뉴를 뺀 4인 시나리오를 끝까지 통과했고, 붙여넣기 경로의 단계 수와 플랫폼 정책 재확인 결과를 [e2e.md](e2e.md)에 남겼다. 실기기 2대 실행, 공개 HTTPS 초대 링크 참여, 공유 메뉴 경로의 단계 수는 오너 확인으로 남겨 첫 항목을 체크하지 않는다. 정책 재확인은 [e2e.md](e2e.md) 6장에 기록하고 찾은 변경을 결정으로 정해 두 번째 항목을 체크한다. 카카오 데이터 저장은 [D50](decisions.md#d50-kakao-local-응답-저장-불가와-mvp-제약), 인스타그램과 네이버 블로그 링크 조회는 [D51](decisions.md#d51-인스타그램과-네이버-블로그-링크의-메타데이터-미조회)이다.

### Q-05 비밀 정보 검사 `repo`

- [x] CI의 비밀 정보 검사와 앱 번들 문자열 검사 (NFR-004)

## M5 확장(Should)

범위 제외([D52](decisions.md#d52-확장m5-범위-제외)). 2026-12-08 오너 결정으로 이번 MVP에서 하지 않는다. 열린 PR #36(X-04), #39(X-03)은 병합하지 않고 보류한다. 아래 항목은 다시 시작할 때를 위해 남기고 체크하지 않는다.

### X-01 AI로 다시 찾기 `server`

- [ ] LLM 단서 추출 어댑터(구조화 출력)와 `?mode=ai`, 모델과 호출 비용 결정 기록 (FR-007)
- [ ] 예외: 스키마 불일치·거부·8초 초과·결과 없음이면 공유 항목을 바꾸지 않고 422 `AI_NO_RESULT`, 규칙 기반 결과 유지 (TC-19, NFR-001)
- [ ] LLM에는 단서 추출에 필요한 텍스트만 보내고 닉네임·토큰은 보내지 않음 (16.2)

### X-02 스크린샷 글자 인식 `server`

- [ ] 스크린샷 → 글자 인식 → 단서 → 검색 — `POST /v1/trips/{trip_id}/screenshots` (FR-008)
- [ ] 예외: JPG·PNG가 아니거나 10MB 초과 422 `INVALID_IMAGE` (US-06)
- [ ] 예외: Q-01의 호출 제한을 함께 적용, 넘으면 429 `RATE_LIMITED` (NFR-008)
- [ ] 예외: 글자·단서가 없으면 NEEDS_INPUT(`NO_CLUE`)으로 항목을 만들고, 글자 인식 장애는 항목 없이 503 `EXTERNAL_UNAVAILABLE` (US-06, 15)
- [ ] 원본 이미지와 인식한 글자는 저장하지 않고 단서만 남김 (16.2)

### X-03 후보 의견 `server`

- [ ] 의견 작성·목록 — `POST·GET /v1/candidates/{candidate_id}/comments` (FR-019)
- [ ] 예외: 본문 1~300자 (13.2 Comment)

### X-04 앱 AI로 다시 찾기·스크린샷 `app`

- [ ] S6 'AI로 다시 찾기', 실패하면 보던 결과를 두고 직접 검색 안내 (FR-007, NFR-001)
- [ ] S5 스크린샷 올리기, 글자 인식 장애면 다시 올리기·장소명 입력 안내 (FR-008, US-06)

### X-05 앱 지도 보기·의견 `app`

- [ ] 후보 위치 지도 보기 (FR-013)
- [ ] S8 의견 작성·목록, 민감 정보 입력 자제 안내 (FR-019, NFR-007)

## 후속(Could)

- FR-020 지역별 인기 후보는 데이터가 쌓인 뒤 다룬다(설계서 7장). 이번 계획에는 넣지 않는다.
