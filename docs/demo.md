# 바모스 시연

4인 여행방에서 공유한 링크가 후보가 되고, 일행의 의사 표시를 거쳐 방장이 확정하기까지를 보여 주는 시연 자료다. 화면은 Q-04 E2E 실행([e2e.md](e2e.md))에서 찍은 캡처와 녹화다. 완료 결과는 [result.md](result.md)에 있다.

캡처 22장 중 단계 7·13·15·21·22번의 캡처(`07`·`12`·`13`·`19`·`20` 파일)는 최종 코드 `a422f5c`의 두 번째 E2E 실행에서, 나머지는 `76230e7`의 첫 실행에서 찍었다. 나머지 화면은 두 실행에서 같다. 녹화와 GIF는 첫 실행 것이라 PR #40이 더한 S7의 "여행방 목록으로", S6의 "후보 보기", S9의 "확정 추천"이 없다([e2e.md](e2e.md) 3장 두 번째 실행).

시연은 iOS 26.5 시뮬레이터 2대(방장 지수, 일행 하늘)와 같은 서버 API를 직접 부르는 일행 2명(민호, 서연)으로 진행했다. 장소 검색과 링크 조회는 외부 요청을 하지 않는 fake 구현이고, 장소는 지어낸 예시(바모스커피 해운대점, 바모스국밥 해운대점, 바모스 전망대)다. 공유 메뉴 수신과 실기기 화면은 이 자료에 없다.

## 녹화와 GIF

| 자료 | 내용 |
|---|---|
| [q04-e2e-side-by-side.mp4](demo/q04-e2e-side-by-side.mp4) | 방장(왼쪽)과 일행(오른쪽) 시뮬레이터를 나란히 붙인 전체 흐름, 약 4분, 3.6MB |
| [share-flow.gif](demo/share-flow.gif) | 일행이 링크를 붙여넣어 후보로 저장하기까지(아래 2절, 9~13번) |

<img src="demo/share-flow.gif" width="240" alt="링크 붙여넣기부터 후보 저장까지">

## 시연 시나리오

여행방은 "부산 겨울 여행"(부산, 2026-12-19~2026-12-21)이다. 단계 번호는 [e2e.md](e2e.md) 3장 체크리스트의 번호다.

### 1. 여행방 만들기와 초대

방장이 여행방을 만들고 초대 링크를 복사한다. 일행은 초대 주소를 열어 앱으로 들어오고 닉네임만 입력해 참여한다. 회원가입은 없다(FR-009, FR-014).

| # | 화면 | 설명 |
|---|---|---|
| 1 | S2 여행방 목록 | 방장이 앱을 처음 연다. 기기 등록은 화면 뒤에서 끝난다 |
| 2 | S3 여행방 만들기 | 이름, 지역, 날짜, 방장 닉네임을 입력한다 |
| 3 | S4 초대 공유 | 초대 링크를 복사한다. 토큰은 앞 4자만 보인다 |
| 4~5 | 초대 안내 페이지 → S1 | 일행이 Safari에서 초대 주소를 열고 "열기"로 앱에 들어온다 |
| 6~7 | S1 → S7 | 닉네임 "하늘"로 참여하고 후보 목록으로 간다. 초대 링크로 앱을 처음 열었으므로 S7 위에 "여행방 목록으로" 버튼이 있다 |
| 8 | - | 민호와 서연이 API로 참여해 멤버가 4명이 된다 |

<img src="demo/01-host-home.png" width="180" alt="1 방장 여행방 목록"> <img src="demo/02-host-create-trip.png" width="180" alt="2 여행방 만들기"> <img src="demo/03-host-invite.png" width="180" alt="3 초대 공유"> <img src="demo/04-guest-invite-page.png" width="180" alt="4 초대 안내 페이지">

<img src="demo/05-guest-join.png" width="180" alt="5 닉네임 입력"> <img src="demo/06-guest-nickname.png" width="180" alt="6 닉네임 입력값"> <img src="demo/07-guest-trip.png" width="180" alt="7 참여 후 후보 목록">

### 2. 공유한 링크를 후보로 저장

일행이 네이버 지도 공유 텍스트를 붙여넣어 저장하고, 장소를 확인해 후보로 담는다. 여행방 선택 → 장소 확인 → 저장의 세 단계다(설계서 2.5, NFR-003).

| # | 화면 | 설명 |
|---|---|---|
| 9~10 | S5 공유 받기 | 링크를 붙여넣고 저장한다. 서버는 외부 호출 없이 먼저 저장한다(NFR-002) |
| 11 | S6 장소 확인 | 공유 텍스트에서 "바모스커피 · 해운대점" 단서를 찾고 검색 결과를 보여 준다 |
| 12 | S6 장소 선택 | 결과를 고르면 범주 기본값(카페·디저트)이 채워진다. 추천 이유를 쓴다 |
| 13 | S6 저장 완료 | 후보에 저장된다. "후보 보기"로 저장한 후보의 상세(S8)를 연다 |
| 14 | - | 민호가 블로그 링크로 국밥, 서연이 인스타그램 링크로 전망대와 같은 카페를 담는다. 같은 카페는 새 후보가 되지 않고 출처가 2개로 늘어난다(FR-012) |
| 15 | S7 후보 목록 | 후보 3개와 범주, 의사 집계가 보인다. 7번처럼 "여행방 목록으로" 버튼이 있다 |

<img src="demo/08-guest-paste-share.png" width="180" alt="9 링크 붙여넣기"> <img src="demo/09-guest-share-saved.png" width="180" alt="10 저장 완료"> <img src="demo/10-guest-place-suggestions.png" width="180" alt="11 장소 검색 결과"> <img src="demo/11-guest-place-selected.png" width="180" alt="12 장소 선택">

<img src="demo/12-guest-candidate-saved.png" width="180" alt="13 후보 저장"> <img src="demo/13-guest-candidate-list.png" width="180" alt="15 후보 목록">

### 3. 의사 표시

멤버마다 후보에 가고 싶어요·상관없어요·어려워요를 남긴다. 어려워요는 사유를 반드시 고른다(FR-015, FR-016).

| # | 화면 | 설명 |
|---|---|---|
| 16 | S8 후보 상세 | 하늘이 카페에 가고 싶어요를 남긴다. 출처 링크 2개가 보인다 |
| 17~18 | S7, S8 | 방장도 카페에 가고 싶어요를 남긴다 |
| 19 | S8 어려워요 | 방장이 국밥에 어려워요, 사유 "식단"과 메모를 남긴다 |
| 20 | S8 | 나머지 일행이 의사를 남긴다(전망대는 방장 미투표 1) |

<img src="demo/14-guest-vote.png" width="180" alt="16 일행 의사 표시"> <img src="demo/15-host-candidate-list.png" width="180" alt="17 방장 후보 목록"> <img src="demo/16-host-vote-want.png" width="180" alt="18 방장 가고 싶어요"> <img src="demo/17-host-vote-hard.png" width="180" alt="19 어려워요와 사유">

<img src="demo/18-guest-vote-others.png" width="180" alt="20 나머지 의사 표시">

### 4. 결과와 확정

결과 화면은 후보를 합의 가능, 조율 필요, 관심 낮음으로 나눈다. 방장이 합의된 카페를 확정하면 확정 목록에 모이고, 그 후보의 의사 표시는 잠긴다(FR-017, FR-018).

| # | 화면 | 설명 |
|---|---|---|
| 21 | S9 결과 | 합의 가능 카페("확정 추천"), 조율 필요 국밥(식단 1명과 메모), 관심 낮음 전망대 |
| 22 | S9 확정 | 방장이 카페를 확정한다. 확정과 확정 취소는 방장에게만 보인다 |
| 23 | S10 확정 목록 | 카페·디저트 묶음에 원문 링크 2개가 있다 |
| 24 | S8 잠금 | 일행이 카페를 다시 열면 의사 버튼이 잠겨 있다 |

<img src="demo/19-host-results.png" width="180" alt="21 결과"> <img src="demo/20-host-confirmed.png" width="180" alt="22 방장 확정"> <img src="demo/21-host-decisions.png" width="180" alt="23 확정 목록"> <img src="demo/22-guest-locked.png" width="180" alt="24 확정 후 잠금">

## 시연 환경 다시 만들기

준비물은 루트 [README](../README.md)의 실행 방법과 같다. iOS 시뮬레이터에는 Xcode가 필요하다. Q-04 실행은 Xcode 27.2와 iOS 26.5 시뮬레이터(iPhone 17 Pro, iPhone Air)를 썼다.

### 서버(fake 모드)

```bash
cd server
uv sync
cp .env.example .env
uv run alembic upgrade head
uv run uvicorn vamos.main:app --no-access-log --ws none
```

`.env.example`의 기본값이 fake 모드다(`PLACE_SEARCH_PROVIDER=fake`, `LINK_FETCHER=fake`, `PUBLIC_BASE_URL=http://localhost:8000`). 외부 키와 네트워크가 필요 없다. 기본 DB는 SQLite이고, Q-04처럼 PostgreSQL 17을 쓰려면 README의 PostgreSQL 절을 따른다. `http://localhost:8000/health`가 `{"status":"ok"}`면 준비가 끝났다.

### 앱(시뮬레이터 2대)

```bash
cd app
npm ci
cp .env.example .env
npx expo run:ios --configuration Release --device "iPhone 17 Pro"
npx expo run:ios --configuration Release --device "iPhone Air"
```

`.env`의 `EXPO_PUBLIC_API_BASE_URL`은 기본값 `http://localhost:8000`을 그대로 쓴다. Release 빌드는 JS 번들을 앱에 넣으므로 Metro 개발 서버 없이 돈다. 두 번째 명령은 같은 앱을 다른 시뮬레이터에 빌드해 설치한다. 이 명령이 만드는 `app/ios/`와 `package.json`의 스크립트 변경은 커밋하지 않는다. 이 문서를 쓰면서는 시뮬레이터용 Release 빌드(`--device generic`)까지만 다시 확인했고, 시뮬레이터 설치 단계는 다시 실행하지 않았다.

일행 시뮬레이터에서 초대 주소를 열려면 방장이 S4에서 복사한 주소를 다음처럼 연다.

```bash
xcrun simctl openurl "iPhone Air" "http://localhost:8000/i/{invite_token}"
```

9번에서 일행이 붙여넣은 공유 텍스트는 아래와 같다(캡처 `08-guest-paste-share.png`의 입력값). 링크는 지어낸 예시다. 붙여넣기 전에 일행 시뮬레이터의 클립보드에 넣는다.

```bash
printf '%s' '📍 바모스커피 해운대점 바다 보이는 카페 https://naver.me/xAbC123' | xcrun simctl pbcopy "iPhone Air"
```

### 시드와 API 일행

시드 데이터는 따로 없다. 여행방과 후보는 시나리오를 진행하며 만든다. 시뮬레이터가 2대뿐이라 나머지 일행 2명은 API로 참여·공유·의사 표시를 한다. 요청 순서와 본문은 [e2e.md 부록 A](e2e.md#부록-a-api-일행의-요청)에 있다. 위 세 장소는 fake 장소 검색의 고정 데이터(`server/src/vamos/adapters/fake_place_search.py`)에 있으므로, 9번 텍스트와 부록 A의 공유 텍스트를 그대로 쓰면 같은 장소가 나온다.

## 발표 요점

- 문제: 여행 후보는 인스타그램·블로그·지도 앱에 흩어지고, 단톡방 투표는 찬반만 있어 "못 가는 이유"가 드러나지 않는다(설계서 2.2).
- 공유 한 번이 후보가 된다: 붙여넣기에서 후보 저장까지 세 단계였다. 장소를 찾지 못해도 미확인으로 남아 잃지 않는다.
- 같은 장소는 하나로 합친다: 다른 사람이 다른 링크로 담아도 후보는 하나이고 출처가 늘어난다.
- '어려워요'와 사유가 차별점이다: 인기투표가 아니라 조율이 필요한 후보와 그 이유가 결과에 드러난다.
- 방장이 확정하면 의사 표시가 잠기고 범주별 확정 목록이 남는다.
- 한계도 함께 말한다: 시뮬레이터와 fake 장소 데이터로 검증했고, 실기기·공유 메뉴·실제 Kakao 검색·매칭률 실측·파일럿은 남은 일이다([result.md](result.md) 8장).
