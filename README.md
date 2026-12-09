# 바모스(Vamos)

> 공유한 링크가 여행 후보가 되는 서비스

인스타그램·블로그·지도 앱에서 본 장소를 휴대폰 공유 버튼으로 보내면, 바모스가 그 링크를 여행 후보로 바꾼다. 일행은 후보마다 의사를 표시하고, 방장은 합의된 곳부터 확정한다. 바모스(Vamos)는 스페인어로 "가자!"라는 뜻이다.

| ① 공유 | ② 장소 확인 | ③ 후보 저장 | ④ 의사 표시 | ⑤ 확정 |
|---|---|---|---|---|
| 다른 앱에서 바모스로 공유하거나 링크를 붙여넣는다 | 링크에서 찾은 장소가 맞는지 고른다 | 범주별 후보 목록에 담고, 같은 장소는 하나로 합친다 | 가고 싶어요 / 상관없어요 / 어려워요(사유 필수) | 방장이 확정 목록에 정리한다 |

MVP를 마무리했다. 설계서의 Must 15개를 구현했다. 품질 검증(M4)은 자동 검증과 시뮬레이터 E2E까지 완료했고, 실기기 E2E(Q-04)와 링크 실측(Q-03)은 오너 확인 대기다. 확장(M5)은 범위에서 뺐다([D52](docs/decisions.md#d52-확장m5-범위-제외)). 확인한 것과 남은 일은 [완료 결과](docs/result.md), 시연 순서와 화면은 [시연](docs/demo.md)에 있다. 항목별 진행은 [기능 목록](docs/README.md)의 체크로 확인한다.

## 🔍 진행 방식

우아한테크코스 프리코스의 진행 방식을 따른다([D2](docs/decisions.md#d2-문서-방식)). 요구 사항은 기능, 프로그래밍, 과제 진행의 세 가지다. 구현 전에 기능 목록을 정리하고, 기능 목록 항목 단위로 커밋한다.

## 🚀 기능 요구 사항

범위는 MoSCoW로 나눈다. MVP는 Must 15개가 공유부터 확정까지 끝까지 동작하는 상태다.

| 우선순위 | 요구사항 |
|---|---|
| Must (15) | 공유 메뉴·붙여넣기 수집(FR-001, FR-002), 링크 해석과 장소 검색(FR-003, FR-004), 장소 확정(FR-005), 미확인 보관(FR-006), 여행방(FR-009), 후보 목록(FR-010), 범주와 추천 이유(FR-011), 중복 통합(FR-012), 초대와 닉네임 참여(FR-014), 3종 의사 표시(FR-015), 어려워요 사유(FR-016), 집계(FR-017), 방장 확정(FR-018) |
| Should (4) | AI로 다시 찾기(FR-007), 스크린샷 글자 인식(FR-008), 지도 보기(FR-013), 후보 의견(FR-019). 이번 MVP에서 범위 제외(D52) |
| Could (1) | 지역별 인기 후보(FR-020), 후속 |
| Won't | 인스타그램 DM 수집, 사진만으로 장소 특정, 자동 크롤링, 일정표·동선, 예약·결제, 실시간 채팅, 이메일·소셜 회원가입, 웹 버전, 해외 장소 검색 |

주요 규칙은 다음과 같다.

- 공유 항목은 외부 호출 없이 먼저 저장한다. 장소를 찾지 못해도 미확인으로 남아 잃지 않는다(FR-006, NFR-002).
- 장소는 사용자가 검색 결과에서 고른 뒤에만 후보가 된다(FR-005).
- 같은 여행방에 같은 장소가 다시 들어오면 새 후보를 만들지 않고 출처를 더한다(FR-012).
- '어려워요'는 사유를 반드시 고른다. 결과 화면은 합의 가능, 조율 필요, 관심 낮음으로 나눈다(FR-016, FR-017).
- 확정과 확정 취소는 방장만 한다. 확정된 후보의 의사 표시는 잠긴다(FR-018).

구현 순서와 예외 처리는 [기능 목록](docs/README.md), 요구사항 전체는 [설계서](docs/design.md) 4~8장, 요청·응답 형식은 [API 계약](docs/api.md)에 있다.

## 🎯 프로그래밍 요구 사항

### 기술 스택

| 구분 | 선택 |
|---|---|
| 앱 | Expo SDK 58, React Native 0.88, TypeScript 6.0, Expo Router, Node.js 24.3.0 이상(24.x) |
| 서버 | Python 3.12, FastAPI, Pydantic, uv |
| DB | PostgreSQL 17(docker compose), 로컬 기본값과 테스트는 SQLite |
| 장소 검색 | Kakao Local API. 기본값은 키가 필요 없는 fake 구현 |
| 품질 도구 | 서버: ruff, mypy(strict), pytest / 앱: ESLint, Prettier, tsc, Jest, React Native Testing Library |
| CI | GitHub Actions. PR마다 서버와 앱을 검사한다 |

버전과 선택 이유는 [D8~D10](docs/decisions.md#d8-기술-스택과-버전)에 있다.

### 품질 기준

- 기능 목록의 동작은 테스트로 확인한다. 서버는 pytest, 앱은 Jest로 확인한다.
- 린트, 포맷, 타입 검사, 테스트가 모두 통과해야 PR을 병합한다. CI가 PR마다 같은 명령을 실행한다.
- 라우터는 요청 검증, 인증·권한 확인, 응답 변환만 맡는다. 업무 규칙은 서비스 계층에 둔다(설계서 9.3).
- 외부 API(장소 검색, 링크 조회, LLM, 글자 인식)는 인터페이스 뒤에 둔다. 기본값은 fake 구현이고, 실제 연동은 환경 변수로 켠다([D11](docs/decisions.md#d11-외부-연동-기본값)).
- 비밀값은 환경 변수로만 받는다. 저장소에는 `.env.example`만 두고, 앱 번들에는 외부 API 키를 넣지 않는다(NFR-004).
- 함수는 한 가지 일만 하도록 작게 나눈다.

## ✏️ 과제 진행 요구 사항

- 구현 전에 [docs/README.md](docs/README.md)에 기능 목록을 정리한다. 구현한 항목은 그 PR에서 체크한다.
- 기능 목록 항목 하나를 커밋 하나로 만든다.
- 커밋 메시지는 [AngularJS Git Commit Message Conventions](https://gist.github.com/stephenparish/9941e89d80e2bc58a153)의 `type(scope): subject` 형식을 따른다. type은 feat, fix, docs, style, refactor, test, chore 중 하나이고, 제목은 한국어로 쓰고 끝에 마침표를 찍지 않는다.
- 작업 단위마다 브랜치 → PR → CI 통과 → 리뷰 → 수정 → merge commit 순서로 진행한다([D3](docs/decisions.md#d3-작업-흐름)). 리뷰는 구현 세션과 다른 AI 세션의 교차 리뷰다. 처음에는 주로 Codex가, #30부터는 Gemini·Claude가 맡았다([D54](docs/decisions.md#d54-pr-리뷰와-감사의-주체-변경)). 작업 단위는 [개발 계획](docs/plan.md)에 있다.
- PR은 [템플릿](.github/pull_request_template.md)을 채운다.
- 설계서에 없거나 설계서와 다르게 정한 내용은 [결정 기록](docs/decisions.md)에 남긴다.

## 실행 방법

준비물은 Python 3.12와 [uv](https://docs.astral.sh/uv/) 0.11 이상, Node.js 24.3.0 이상(24.x)과 npm이다. PostgreSQL을 쓰려면 Docker가 필요하다.

### 서버

```bash
cd server
uv sync
cp .env.example .env
uv run alembic upgrade head
uv run uvicorn vamos.main:app --reload
```

`uv run alembic upgrade head`는 `DATABASE_URL`의 DB에 테이블을 만들거나 최신 스키마로 바꾼다. 기본 DB는 `server/vamos.db`(SQLite)다. 스키마가 바뀐 코드를 받으면 다시 실행한다.

`http://localhost:8000/health`가 `{"status":"ok"}`를 돌려주면 정상이다. API 문서는 `http://localhost:8000/docs`에서 본다. 환경 변수는 [server/.env.example](server/.env.example)에 설명이 있다.

기본 설정은 외부 요청을 하지 않는 fake 구현을 쓴다. 실제 장소 검색은 `server/.env`에 `PLACE_SEARCH_PROVIDER=kakao`와 `KAKAO_REST_API_KEY`를, 링크의 제목과 설명 조회는 `LINK_FETCHER=http`를 설정하면 켜진다. 인스타그램과 네이버 블로그 링크는 설정과 관계없이 조회하지 않는다([D51](docs/decisions.md#d51-인스타그램과-네이버-블로그-링크의-메타데이터-미조회)). 설정을 바꾸면 서버를 다시 시작한다.

```bash
uv run ruff check .          # 린트
uv run ruff format --check . # 포맷
uv run mypy                  # 타입 검사
uv run pytest                # 테스트
```

#### 외부 API 호출 수 집계

Uvicorn의 기본 INFO 로그에 링크 조회와 장소 검색의 결과가 JSON 한 줄로 남는다. 예시는 카카오 장소 검색이 성공한 경우다.

```json
{"provider":"kakao_local","kind":"place_search","outcome":"success"}
```

하루치 서버 로그에서 아래처럼 제공자와 호출 종류의 조합별로 호출을 센다. 예시의 `server.log`는 로그 수집기에서 한국 시간 기준 하루(00:00~24:00)로 잘라 조회한 파일이다. Uvicorn의 `INFO:` 접두사가 붙은 줄도 집계된다.

```sh
awk -F '"' '
  /\{"provider":"[^"]+","kind":"[^"]+","outcome":"(success|failure|cache_hit)"\}$/ {
    key = $4 "/" $8
    total[key]++
    if ($12 != "cache_hit") calls[key]++
  }
  END {
    for (key in total)
      printf "%s 호출=%d 전체=%d\n", key, calls[key], total[key]
  }
' server.log | sort
```

호출 열은 과금 대조에 쓰는 실제 시도(`success`, `failure`)의 수다. 전체 열은 캐시 적중까지 센다. `kakao_local`의 재시도는 실제 HTTP 시도마다 한 건이다. 일반 링크 조회(`http`)는 리다이렉트를 포함한 조회 한 번을 한 건으로 센다. `fake`는 외부 요청을 하지 않는 테스트용 제공자이고, `other`는 다른 주입 구현이다.

### 앱

```bash
cd app
npm ci
cp .env.example .env
npm start
```

앱은 `.env`의 `EXPO_PUBLIC_API_BASE_URL`에 적은 서버로 요청한다. 시뮬레이터·에뮬레이터·실기기별 값은 [app/.env.example](app/.env.example)에 설명이 있다. Expo 개발 서버가 뜨면 iOS 시뮬레이터나 Android 에뮬레이터로 연다.

```bash
npm run typecheck    # 타입 검사
npm run lint         # 린트
npm run format:check # 포맷
npm test             # 테스트

# 앱 번들 비밀 정보 검사(CI의 app bundle 작업과 같다). dist/는 커밋하지 않는다.
npx expo export --output-dir dist && npm run check:bundle-secrets -- dist
```

### 공유 수신 확인(개발 빌드)

다른 앱의 공유 메뉴로 받는 기능은 Expo Go에서 동작하지 않는다. `expo-sharing`의 config plugin이 만든 네이티브 설정(Android 인텐트 필터, iOS 공유 확장)이 들어간 개발 빌드로 확인한다([D31](docs/decisions.md#d31-공유-수신-라이브러리와-앱-번들-id)).

```bash
cd app
npx expo run:android # Android SDK 필요
npx expo run:ios     # Xcode 필요. 실기기는 --device를 붙이고, App Group 때문에 Apple 개발자 계정 설정이 필요할 수 있다
```

이 명령은 `ios/`, `android/`를 만들면서 `package.json`의 `android`·`ios` 스크립트도 바꾼다. 생성물과 스크립트 변경은 커밋하지 않는다.

Android 에뮬레이터에서는 다음 명령으로 공유를 흉내 내고, 받을 앱 목록이 뜨면 바모스를 고른다. iOS 시뮬레이터에서는 Safari의 더 보기(⋯) → 공유에서 바모스를 고른다.

```bash
adb shell am start -a android.intent.action.SEND -t text/plain --es android.intent.extra.TEXT "https://naver.me/example"
```

공유로 앱이 열리면 공유 받기 화면(S5)이 받은 링크·텍스트를 입력란에 채운다. 이 값을 보낸 URL·텍스트와 대조한다([D42](docs/decisions.md#d42-공유-메뉴-수신과-s5-밖-재전송), [D48](docs/decisions.md#d48-검증-감사앱-보완)). iOS 시뮬레이터에서는 Safari URL 수신만 확인했다. Android 에뮬레이터 대조, iOS·Android 실기기의 출처 3종 수신, 개인정보를 제거한 R-03용 공유 텍스트 예시 수집은 오너 확인으로 남았다([e2e.md](docs/e2e.md) 3장).

### 개발용 HTTPS 주소(실기기)

실기기의 앱과 초대 링크는 개발 서버에 공개 HTTPS 주소로 접속한다. 계정 없이 쓰는 Cloudflare 임시 터널(Quick Tunnel)로 로컬 서버에 `https://<임의 이름>.trycloudflare.com` 주소를 붙인다([D37](docs/decisions.md#d37-개발용-https-주소)). 주소를 아는 사람은 누구나 개발 서버에 접속할 수 있으므로 확인이 끝나면 터널을 끈다(Ctrl+C).

1. [cloudflared](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/)를 설치한다. macOS는 `brew install cloudflared`다.
2. 서버는 `server`에서 `uv run uvicorn vamos.main:app --reload --no-access-log --ws none`으로 실행한다. 이미 실행 중이면 이 명령으로 다시 시작한다. 다른 터미널에서 터널을 연다.

   ```bash
   cd server
   uv run scripts/dev_tunnel.py
   ```

3. 스크립트가 알려 주는 주소를 `server/.env`의 `PUBLIC_BASE_URL`과 `app/.env`의 `EXPO_PUBLIC_API_BASE_URL`에 넣는다. 주소 끝에 `/`를 붙이지 않는다.
4. 2단계의 명령으로 서버를 다시 시작하고, Expo 개발 서버도 다시 시작한다.
5. 휴대폰 브라우저로 공개 주소의 `/health`를 열거나, 아래 예시의 주소를 스크립트가 알려 준 주소로 바꿔 실행한다. HTTP 200과 `{"status":"ok"}`가 오면 정상이다. 새 주소는 열리기까지 몇 초 걸릴 수 있다.

   ```bash
   PUBLIC_BASE_URL=https://example.trycloudflare.com
   curl -i "$PUBLIC_BASE_URL/health"
   ```

터널 주소는 터널을 다시 열 때마다 바뀐다. 그때마다 3~5단계를 다시 한다. 이전 주소로 만든 초대 링크는 열리지 않으므로 초대 링크를 재발급한다.

`--no-access-log`는 Uvicorn의 접근 로그를 끈다. `--ws none`은 WebSocket 처리를 꺼서 거부된 핸드셰이크의 요청 주소가 오류 로그에 남는 것을 막는다. 터널 스크립트는 cloudflared의 기본 설정 파일을 불러오지 않고 `http://127.0.0.1:8000`에 연결한다. 파일 로그를 끄고 HTTP URL의 쿼리를 뺀 뒤 `/i/`, `/v1/invites/` 뒤의 토큰을 `***`로 바꿔 출력한다. URL 인코딩이 들어간 초대 경로는 로그 한 줄을 가린다([D21](docs/decisions.md#d21-초대-토큰-경로의-로그-보호)).

검증할 때는 임의 토큰을 사용한다. 터널을 연 상태에서 공개 주소로 아래 요청을 보내고 서버 터미널에 `test-token` 원문이 없는지 확인한다. 터널의 실패 로그를 확인하려면 Uvicorn을 잠시 멈춘 뒤 같은 요청을 보낸다. 터널 터미널에서 토큰 자리가 `***`로 표시되는지 확인한 다음 Uvicorn을 다시 시작한다. 터널 도구가 없는 환경에서는 `PUBLIC_BASE_URL=http://127.0.0.1:8000`으로 설정해 서버 로그를 확인할 수 있다.

```bash
curl -i "$PUBLIC_BASE_URL/i/test-token"
curl -i -X POST "$PUBLIC_BASE_URL/v1/invites/test-token/join"
```

### PostgreSQL(선택)

```bash
docker compose up -d db
```

`server/.env`의 `DATABASE_URL`을 `postgresql+psycopg://vamos:vamos@localhost:5432/vamos`로 바꾸고 `uv run alembic upgrade head`를 실행한다. 드라이버는 psycopg 3이다([D29](docs/decisions.md#d29-db-드라이버와-마이그레이션)). 이 계정은 로컬 개발 전용이다.

테스트는 기본으로 SQLite에서 돈다. PostgreSQL에서 테스트하려면 같은 주소를 `TEST_DATABASE_URL`로 준다. 테스트마다 새 스키마를 만들어 쓰고 끝나면 지운다. CI는 PR마다 PostgreSQL 17에서도 같은 테스트를 돌린다.

```bash
cd server
TEST_DATABASE_URL=postgresql+psycopg://vamos:vamos@localhost:5432/vamos uv run pytest
```

## 디렉터리 구조

```
.
├─ README.md
├─ docker-compose.yml            # 개발용 PostgreSQL
├─ .gitleaks.toml                # 비밀 정보 검사(gitleaks) 설정과 오탐 예외
├─ .github/
│  ├─ workflows/ci.yml           # PR마다 서버·앱·비밀 정보 검사
│  └─ pull_request_template.md
├─ docs/                         # 아래 문서 표, demo/는 시연 캡처·GIF·녹화
├─ server/                       # FastAPI 서버
│  ├─ pyproject.toml, uv.lock    # 의존성(uv)
│  ├─ .env.example               # 환경 변수 예시
│  ├─ alembic/                   # DB 마이그레이션
│  ├─ scripts/                   # 개발용 터널(dev_tunnel.py), 링크 측정(measure_links.py)
│  ├─ src/vamos/
│  │  ├─ main.py                 # 앱 생성, 미들웨어와 라우터 등록
│  │  ├─ api/                    # 라우터: 요청 검증, 인증·권한, 응답 변환
│  │  ├─ services/               # 업무 규칙: 여행방, 초대, 공유, 해석, 후보, 의사 표시, 집계
│  │  ├─ repositories/           # DB 연결, 데이터 모델, 조회
│  │  ├─ resolver/               # 출처 판별, 링크 메타데이터 조회, 단서 추출
│  │  ├─ adapters/               # 장소 검색(fake, Kakao Local), 캐시
│  │  └─ core/                   # 설정, 오류, 인증, 권한, 호출 제한, 지역, 접근 로그
│  └─ tests/
└─ app/                          # Expo 앱
   ├─ app.json
   ├─ package.json
   ├─ scripts/                   # 앱 번들 비밀 정보 검사
   ├─ src/
   │  ├─ app/                    # Expo Router 화면(S1~S10, 미확인 목록)
   │  ├─ api/, auth/             # API 클라이언트, 기기 토큰
   │  ├─ theme/                  # 디자인 토큰(색·간격·글자), 글꼴, 헤더 모양
   │  ├─ ui/                     # 화면이 함께 쓰는 버튼·카드·칩 등 공용 컴포넌트
   │  ├─ trips/, join/           # 여행방·초대 참여 화면 모듈
   │  ├─ share/, resolve/        # 공유 받기·임시 보관함, 장소 확인 화면 모듈
   │  ├─ candidate-list/         # 후보 목록 화면 모듈
   │  ├─ candidate-detail/       # 후보 상세·의사 표시 화면 모듈
   │  ├─ results/                # 결과·확정 목록 화면 모듈
   │  └─ __tests__/
   └─ assets/                    # 앱 아이콘·이미지, fonts/(Pretendard와 라이선스)
```

화면별 경로 파일과 모듈 폴더는 [plan.md](docs/plan.md) 3.4에 있다.

## 문서

| 문서 | 내용 |
|---|---|
| [docs/result.md](docs/result.md) | 완료 결과. 구현 상태, 테스트, 성공 기준 대비, 제약과 남은 일 |
| [docs/demo.md](docs/demo.md) | 시연. 4인 시나리오 화면, 녹화, 시연 환경 재현 방법 |
| [docs/README.md](docs/README.md) | 기능 목록. 구현 순서와 예외 처리, 요구사항 ID, 진행 체크 |
| [docs/plan.md](docs/plan.md) | 개발 계획. 마일스톤, 작업 단위, 병렬 진행, 수용 기준 |
| [docs/api.md](docs/api.md) | API 계약. 엔드포인트, 요청·응답, 오류 코드 |
| [docs/decisions.md](docs/decisions.md) | 결정 기록 |
| [docs/test-matrix.md](docs/test-matrix.md) | 설계서 테스트 케이스 TC-01~TC-21과 테스트의 대응표 |
| [docs/e2e.md](docs/e2e.md) | E2E 체크리스트와 실행 기록, 외부 플랫폼 정책 재확인 |
| [docs/link-measurement.md](docs/link-measurement.md) | 링크 테스트 세트 측정 방법과 상태(매칭률 미측정) |
| [docs/design.md](docs/design.md) | 프로젝트 설계서 |
