# 바모스 API 계약

앱과 서버가 함께 지키는 API 계약이다. 설계서 12장(API 명세 초안)을 바탕으로 확정했고, 둘이 다르면 이 문서를 따른다([D12](decisions.md#d12-api-계약-기준)). 앱과 서버는 이 문서만 보고 병렬로 구현한다. 계약을 바꾸는 PR은 이 문서를 같은 PR에서 고친다(10장).

## 1. 공통 규칙

- 기본 주소는 `{서버 주소}/v1`이다. 운영용 `GET /health`와 초대 안내 페이지 `GET /i/{invite_token}`만 `/v1` 밖에 있다.
- 요청·응답 본문은 JSON(UTF-8)이다. 스크린샷 업로드만 `multipart/form-data`다.
- JSON 필드 이름은 snake_case다.
- 모든 ID는 UUID 문자열이다. 예: `"7c1e2a54-3f0b-4b8e-9b7a-2d4f1e6c8a90"`.
- 일시는 ISO 8601 UTC(`"2026-12-20T09:30:00Z"`), 날짜는 `"YYYY-MM-DD"`다.
- 응답은 필드를 생략하지 않는다. 값이 없는 필드는 `null`이다.
- 요청의 선택 필드는 생략해도 되고 `null`로 보내도 된다. 둘 다 '값 없음'이다. 다만 `PATCH`는 생략한 필드를 바꾸지 않고, `null`인 필드는 지운다(JSON Merge Patch, RFC 7396과 같은 뜻, D24). 예시는 7.18과 7.19에 있다.
- 서버는 문자열의 앞뒤 공백을 지운 뒤 검사하고 저장한다. 글자 수는 유니코드 코드 포인트 수다.
- MVP의 목록 API는 페이지를 나누지 않는다.
- 이 문서의 예시 값(`○○커피` 등)은 설명용이다.

## 2. 인증과 권한

- `POST /v1/devices`로 기기 토큰을 받는다. 그 밖의 `/v1` 요청은 `Authorization: Bearer {device_token}` 헤더가 필요하다.
- 토큰이 없거나 무효면 401 `UNAUTHORIZED`다. 앱은 저장한 토큰을 지우고 다시 등록한다.
- 권한 표기는 다음과 같다.
  - 없음: 토큰 없이 호출한다.
  - 기기: 등록한 기기 토큰이면 된다.
  - 멤버: 대상 여행방의 멤버여야 한다. 공유 항목·후보 경로는 그 항목이 속한 여행방을 기준으로 한다.
  - 방장: 대상 여행방의 방장(role=HOST)이어야 한다.
- 대상이 없으면 404 `NOT_FOUND`, 멤버가 아니면 403 `NOT_A_MEMBER`, 방장 전용 기능이면 403 `HOST_ONLY`다.
- 오류가 여러 개 겹치면 401을 가장 먼저 돌려준다. 그 밖의 순서는 정하지 않는다.

## 3. 오류

모든 오류는 같은 형식으로 돌려준다.

```json
{
  "error": {
    "code": "HARD_REASON_REQUIRED",
    "message": "어려워요를 고르면 사유를 선택해야 해요.",
    "field": "hard_reason"
  }
}
```

- `code`: 아래 표의 값이다. 앱은 `code`로 처리 방법을 정한다.
- `message`: 사용자에게 그대로 보여 줘도 되는 한국어 문장이다.
- `field`: 입력값 오류일 때 문제가 된 요청 필드 이름이다. 그 밖에는 `null`이다.
- JSON 본문을 디코딩할 수 없으면 422 `INVALID_INPUT`을 반환하며 `field`는 `null`이다. 인증이 필요한 요청에는 2장의 검사 순서를 적용한다.
- 지원하지 않는 HTTP 메서드에 라우터가 405를 반환하면 `Allow` 헤더를 유지하고, 공통 본문의 코드는 `INVALID_INPUT`, `field`는 `null`로 응답한다.
- 429 응답에는 `Retry-After` 헤더(초)를 붙인다.
- 호출 제한은 외부 API를 부를 수 있는 요청(해석, 재검색, 확정, 스크린샷)을 합쳐 사용자당 분당 20회다(NFR-008, D26). 제한에 걸린 요청은 공유 항목을 바꾸지 않는다.
- 기기 등록(`POST /v1/devices`)은 클라이언트 주소(IPv6는 /64 단위)마다 최근 1시간에 10회까지다(D49). 새 기기로 사용자당 호출 제한을 우회하지 못하게 한다. 제한에 걸린 요청은 사용자를 만들지 않는다.

| 코드 | HTTP | 의미 | 메시지 예 | 앱 처리 | 출처 |
|---|---|---|---|---|---|
| `INVALID_URL` | 400 | `url`이 http/https 링크가 아니거나 2048자를 넘음 | 링크를 찾지 못했어요. 장소명을 입력해 주세요. | 장소명 검색 안내 | 설계서 |
| `INVALID_INPUT` | 422 | 요청 형식·길이·값 오류 | 입력값을 확인해 주세요. | `field` 입력란 표시 | 설계서 |
| `INVALID_CATEGORY` | 422 | 범주가 허용값 밖이거나 1~3개가 아님 | 범주는 1~3개를 골라 주세요. | 범주 선택 안내 | 설계서 |
| `HARD_REASON_REQUIRED` | 422 | '어려워요'에 사유 없음 | 어려워요를 고르면 사유를 선택해야 해요. | 사유 선택 강조 | 설계서 |
| `INVALID_IMAGE` | 422 | 이미지 형식·용량 오류(Should) | 이미지는 JPG·PNG 10MB 이하만 올릴 수 있어요. | 허용 형식 안내 | 설계서 |
| `PLACE_NOT_FOUND` | 422 | 고른 장소가 검색 결과에 없음 | 검색 결과가 바뀌었어요. 다시 검색해 주세요. | 다시 검색 | 추가(D14) |
| `AI_NO_RESULT` | 422 | AI 재해석이 장소를 찾지 못함(Should). 공유 항목은 바뀌지 않음 | AI도 찾지 못했어요. 직접 검색해 주세요. | 보던 결과 유지, 검색어 입력 안내 | 추가(D25) |
| `UNAUTHORIZED` | 401 | 기기 토큰 없음·무효 | 다시 시작해 주세요. | 토큰 삭제 후 재등록 | 설계서 |
| `NOT_A_MEMBER` | 403 | 여행방 멤버가 아님 | 여행방 멤버만 볼 수 있어요. | 초대 링크 요청 안내 | 설계서 |
| `HOST_ONLY` | 403 | 방장 전용 기능 | 방장만 할 수 있어요. | 버튼 숨김 | 설계서 |
| `NOT_FOUND` | 404 | 대상이 없음 | 찾을 수 없어요. | 이전 화면으로 | 추가(D15) |
| `NICKNAME_TAKEN` | 409 | 여행방 안 닉네임 중복 | 이미 쓰는 닉네임이에요. | 다른 닉네임 입력 | 설계서 |
| `CANDIDATE_LOCKED` | 409 | 확정된 후보의 의사 변경 | 확정된 후보는 의사를 바꿀 수 없어요. | 잠금 표시 | 설계서 |
| `INVALID_STATE` | 409 | 지금 상태에서 할 수 없는 동작(8장) | 이미 처리된 항목이에요. | 새로고침 | 추가(D15) |
| `INVITE_EXPIRED` | 410 | 만료·재발급·없는 초대 토큰 | 만료된 초대예요. | 방장에게 재요청 안내 | 설계서 |
| `RATE_LIMITED` | 429 | 해석·재검색·확정·스크린샷 요청 또는 기기 등록 한도 초과 | 잠시 후 다시 시도해 주세요. | `Retry-After` 뒤 재시도 | 설계서 |
| `INTERNAL_ERROR` | 500 | 예상하지 못한 서버 오류 | 잠시 후 다시 시도해 주세요. | 재시도 | 추가(D15) |
| `EXTERNAL_UNAVAILABLE` | 503 | 재검색·확정·스크린샷 글자 인식 중 외부 API 장애 | 지금은 장소를 찾을 수 없어요. 나중에 다시 시도해 주세요. | 나중에 다시 | 설계서 |

## 4. 값 목록

| 이름 | 값 | 설명 |
|---|---|---|
| `Role` | `HOST`, `MEMBER` | 방장, 일행 |
| `SourceType` | `INSTAGRAM`, `NAVER_BLOG`, `NAVER_MAP`, `KAKAO_MAP`, `SCREENSHOT`, `OTHER` | 링크 없이 장소명만 입력한 항목은 `OTHER` |
| `ShareStatus` | `RECEIVED`, `NEEDS_CONFIRMATION`, `NEEDS_INPUT`, `CONFIRMED`, `DISCARDED` | 8장 상태 전이 |
| `FailReason` | `METADATA_UNAVAILABLE`, `NO_CLUE`, `NO_RESULT`, `EXTERNAL_TIMEOUT` | 아래 표 |
| `Category` | `FOOD`, `CAFE`, `SIGHT`, `CULTURE`, `SHOP`, `STAY`, `ETC` | 맛집, 카페·디저트, 관광·산책, 체험·문화, 쇼핑, 숙소, 기타. 표시 순서도 이 순서다 |
| `Choice` | `WANT`, `NEUTRAL`, `HARD` | 가고 싶어요, 상관없어요, 어려워요 |
| `HardReason` | `BUDGET`, `DIET`, `DISTANCE`, `SCHEDULE`, `PREFERENCE`, `OTHER` | 예산, 식단(못 먹는 음식), 이동·거리, 일정·시간, 취향, 기타 |
| `CandidateStatus` | `ACTIVE`, `CONFIRMED` | 확정 전, 방장 확정 |
| `Provider` | `KAKAO` | `GOOGLE`은 해외 확장용으로 남겨 둔다(D7) |

`FailReason`은 해석이 NEEDS_INPUT으로 끝난 이유다.

| 값 | 조건 |
|---|---|
| `METADATA_UNAVAILABLE` | 링크의 메타데이터를 얻지 못했고(차단, 시간 초과, 내부 주소), 공유 텍스트에서도 단서를 찾지 못함 |
| `NO_CLUE` | 단서를 찾지 못함(메타데이터를 얻었거나 링크가 없음, 스크린샷에 글자나 단서가 없음) |
| `NO_RESULT` | 단서나 검색어로 검색했지만 결과가 0개 |
| `EXTERNAL_TIMEOUT` | 장소 검색이 시간 초과·한도 초과·오류로 재시도 후에도 실패했거나 기본 해석의 시간 예산(5초)을 넘김 |

## 5. 엔드포인트 목록

| 메서드 | 경로 | 설명 | 권한 | 요구사항 | 작업 단위 |
|---|---|---|---|---|---|
| GET | `/health` | 서버 상태 | 없음 | NFR-009 | P0 |
| GET | `/i/{invite_token}` | 초대 안내 페이지(HTML) | 없음 | FR-014 | S-04 |
| POST | `/v1/devices` | 기기 등록, 토큰 발급 | 없음 | FR-014 | S-02 |
| GET | `/v1/regions` | 지역 목록 | 기기 | FR-009 | S-03 |
| POST | `/v1/trips` | 여행방 생성(요청자가 방장) | 기기 | FR-009 | S-03 |
| GET | `/v1/trips` | 내 여행방 목록 | 기기 | FR-009, FR-006 | S-03 |
| GET | `/v1/trips/{trip_id}` | 여행방 상세 | 멤버 | FR-010 | S-03 |
| POST | `/v1/trips/{trip_id}/invite` | 초대 링크 재발급(이전 링크 무효) | 방장 | FR-014 | S-04 |
| POST | `/v1/invites/{invite_token}/join` | 닉네임으로 참여 | 기기 | FR-014 | S-04 |
| POST | `/v1/trips/{trip_id}/shares` | 공유 항목 저장 | 멤버 | FR-001, FR-002 | S-05 |
| GET | `/v1/trips/{trip_id}/shares` | 공유 항목 목록 | 멤버 | FR-006 | S-05 |
| POST | `/v1/shares/{share_id}/discard` | 공유 항목 버리기 | 멤버 | FR-006 | S-05 |
| POST | `/v1/shares/{share_id}/resolve` | 기본 해석, `?mode=ai`면 AI 재해석 | 멤버 | FR-003, FR-004, FR-007 | S-06, X-01 |
| POST | `/v1/shares/{share_id}/search` | 검색어를 고쳐 다시 검색 | 멤버 | FR-005 | S-06 |
| POST | `/v1/shares/{share_id}/confirm` | 장소 확정 → 후보 생성 또는 병합 | 멤버 | FR-005, FR-011, FR-012 | S-07 |
| GET | `/v1/trips/{trip_id}/candidates` | 후보 목록 | 멤버 | FR-010 | S-08 |
| GET | `/v1/candidates/{candidate_id}` | 후보 상세 | 멤버 | FR-012, FR-016 | S-08 |
| PATCH | `/v1/candidates/{candidate_id}` | 범주·추천 이유 수정 | 멤버 | FR-011 | S-08 |
| PUT | `/v1/candidates/{candidate_id}/vote` | 의사 표시 저장·변경 | 멤버 | FR-015, FR-016 | S-09 |
| GET | `/v1/trips/{trip_id}/results` | 집계 결과 | 멤버 | FR-017 | S-10 |
| POST | `/v1/candidates/{candidate_id}/confirm` | 확정 | 방장 | FR-018 | S-11 |
| DELETE | `/v1/candidates/{candidate_id}/confirm` | 확정 취소 | 방장 | FR-018 | S-11 |
| GET | `/v1/trips/{trip_id}/decisions` | 범주별 확정 목록 | 멤버 | FR-018 | S-11 |
| POST | `/v1/trips/{trip_id}/screenshots` | 스크린샷 글자 인식(Should) | 멤버 | FR-008 | X-02 |
| POST | `/v1/candidates/{candidate_id}/comments` | 의견 작성(Should) | 멤버 | FR-019 | X-03 |
| GET | `/v1/candidates/{candidate_id}/comments` | 의견 목록(Should) | 멤버 | FR-019 | X-03 |

## 6. 공통 객체

응답에 반복해서 나오는 객체다. 예시의 ID는 줄여 썼다.

### 6.1 UserRef

```json
{ "user_id": "2b6f…", "nickname": "서윤" }
```

### 6.2 Member

```json
{ "user_id": "2b6f…", "nickname": "서윤", "role": "HOST", "joined_at": "2026-12-01T10:00:00Z" }
```

### 6.3 Invite

```json
{ "token": "q3ZkP0…", "url": "https://vamos.example.com/i/q3ZkP0…", "expires_at": "2026-12-31T10:00:00Z" }
```

- `token`은 128비트 이상 난수를 base64url로 쓴 값이다. 앱은 형식을 해석하지 않는다.
- `url`은 서버 설정 `PUBLIC_BASE_URL` 뒤에 `/i/{token}`을 붙인 주소다.
- 서버는 토큰 해시만 저장한다. 원문은 여행방 생성과 재발급 응답에만 있다(D13).
- 토큰 원문은 `/i/{token}`과 `/v1/invites/{token}/join` 경로에 들어간다. 서버와 프록시는 이 경로를 로그에 남길 때 토큰 자리를 가린다(예: `/i/***`). 요청이 성공해도, 토큰이 만료돼도 같다(설계서 16.1, D21).

### 6.4 Region

```json
{ "code": "BUSAN", "name": "부산" }
```

지역 코드와 검색 범위는 서버(`core/regions.py`)가 관리한다. 앱은 목록을 하드코딩하지 않는다.

### 6.5 Trip

```json
{
  "trip_id": "9a41…",
  "name": "부산 2박 3일",
  "region_code": "BUSAN",
  "region_name": "부산",
  "start_date": "2026-12-20",
  "end_date": "2026-12-22",
  "my_role": "HOST",
  "members": [
    { "user_id": "2b6f…", "nickname": "서윤", "role": "HOST", "joined_at": "2026-12-01T10:00:00Z" }
  ],
  "candidate_count": 3,
  "confirmed_count": 1,
  "unresolved_count": 1,
  "created_at": "2026-12-01T10:00:00Z"
}
```

- `candidate_count`: 후보 전체(ACTIVE와 CONFIRMED) 수
- `confirmed_count`: CONFIRMED 후보 수
- `unresolved_count`: 미확인 공유 항목 수. 확정 전 상태(RECEIVED, NEEDS_CONFIRMATION, NEEDS_INPUT)를 모두 센다(D18)

### 6.6 TripSummary

```json
{
  "trip_id": "9a41…",
  "name": "부산 2박 3일",
  "region_name": "부산",
  "start_date": "2026-12-20",
  "end_date": "2026-12-22",
  "my_role": "HOST",
  "member_count": 4,
  "candidate_count": 3,
  "unresolved_count": 1,
  "created_at": "2026-12-01T10:00:00Z"
}
```

### 6.7 Share

```json
{
  "share_id": "5d0e…",
  "trip_id": "9a41…",
  "status": "NEEDS_INPUT",
  "source_type": "INSTAGRAM",
  "source_url": "https://www.instagram.com/p/XXXXXXXX/",
  "shared_text": null,
  "meta_title": null,
  "clues": [],
  "fail_reason": "METADATA_UNAVAILABLE",
  "candidate_id": null,
  "shared_by": { "user_id": "2b6f…", "nickname": "서윤" },
  "created_at": "2026-12-01T10:05:00Z",
  "updated_at": "2026-12-01T10:05:03Z"
}
```

- `source_url`: 요청의 `url`, 없으면 공유 텍스트에서 찾은 첫 링크다. 둘 다 없으면 `null`이다.
- `meta_title`: 링크 메타데이터의 제목이다(200자 이하). 설명(og:description)은 단서 추출에만 쓰고 저장하지 않는다(NFR-007).
- `candidate_id`: CONFIRMED일 때 연결된 후보 ID, 그 밖에는 `null`이다.

### 6.8 Clue

```json
{ "name": "○○커피", "branch": "해운대점", "region": "부산" }
```

`branch`와 `region`은 없으면 `null`이다.

### 6.9 PlaceSuggestion

장소 검색 결과 하나다. 저장하지 않는 임시 데이터다(설계서 13.1).

```json
{
  "provider": "KAKAO",
  "provider_place_id": "12345678",
  "name": "○○커피 해운대점",
  "address": "부산 해운대구 ○○동 00-0",
  "road_address": "부산 해운대구 ○○로 00",
  "lat": 35.158,
  "lng": 129.16,
  "category_group_code": "CE7",
  "category_hint": ["CAFE"],
  "place_url": "https://place.map.kakao.com/12345678"
}
```

- `category_hint`: 카카오 그룹 코드로 추천한 범주다(설계서 13.3). 추천할 수 없으면 `["ETC"]`다.
- `address`, `road_address`, `category_group_code`, `place_url`은 없으면 `null`이다.

### 6.10 ResolveResult

해석(resolve), 재검색(search), 스크린샷 인식의 공통 응답이다.

```json
{
  "share_id": "5d0e…",
  "status": "NEEDS_CONFIRMATION",
  "source_type": "INSTAGRAM",
  "query": "○○커피 해운대점",
  "clues": [ { "name": "○○커피", "branch": "해운대점", "region": "부산" } ],
  "suggestions": [
    {
      "provider": "KAKAO",
      "provider_place_id": "12345678",
      "name": "○○커피 해운대점",
      "address": "부산 해운대구 ○○동 00-0",
      "road_address": "부산 해운대구 ○○로 00",
      "lat": 35.158,
      "lng": 129.16,
      "category_group_code": "CE7",
      "category_hint": ["CAFE"],
      "place_url": "https://place.map.kakao.com/12345678"
    }
  ],
  "fail_reason": null
}
```

- `status`는 `NEEDS_CONFIRMATION`(결과 1~5개) 또는 `NEEDS_INPUT`(결과 0개)이다.
- `query`는 검색에 쓴 검색어이고 1~100자다(7.13). 단서가 없어 검색하지 않았으면 `null`이다. 서버가 따로 적용하는 지역 조건(사각 범위, 지역명)은 넣지 않는다. 앱은 '검색어 고치기'의 기본값으로 쓰고, 장소 확정 요청에 그대로 보낸다.
- `suggestions`는 최대 5개다. 카카오맵 링크에서 읽은 장소 ID와 같은 결과가 있으면 1순위다(설계서 10.2).
- `fail_reason`은 NEEDS_INPUT일 때만 값이 있다.

### 6.11 Place

후보에 연결된 장소다. 필드는 PlaceSuggestion에서 `category_hint`를 뺀 것과 같다.

```json
{
  "provider": "KAKAO",
  "provider_place_id": "12345678",
  "name": "○○커피 해운대점",
  "address": "부산 해운대구 ○○동 00-0",
  "road_address": "부산 해운대구 ○○로 00",
  "lat": 35.158,
  "lng": 129.16,
  "category_group_code": "CE7",
  "place_url": "https://place.map.kakao.com/12345678"
}
```

### 6.12 VoteCounts, MyVote

```json
{ "want": 2, "neutral": 1, "hard": 0, "voted": 3, "not_voted": 1 }
```

```json
{ "choice": "HARD", "hard_reason": "DIET", "memo": "회는 못 먹어요", "updated_at": "2026-12-01T11:00:00Z" }
```

- `voted`는 의사를 밝힌 멤버 수, `not_voted`는 전체 멤버 수에서 `voted`를 뺀 값이다.
- MyVote는 요청한 사용자 본인의 의사다. 아직 없으면 `null`이다. 다른 멤버의 개별 의사는 내려주지 않는다(D16).

### 6.13 CandidateSummary

```json
{
  "candidate_id": "c3a0…",
  "trip_id": "9a41…",
  "status": "ACTIVE",
  "place": {
    "provider": "KAKAO",
    "provider_place_id": "12345678",
    "name": "○○커피 해운대점",
    "address": "부산 해운대구 ○○동 00-0",
    "road_address": "부산 해운대구 ○○로 00",
    "lat": 35.158,
    "lng": 129.16,
    "category_group_code": "CE7",
    "place_url": "https://place.map.kakao.com/12345678"
  },
  "categories": ["CAFE"],
  "reason": "바다 보이는 루프탑",
  "added_by": { "user_id": "2b6f…", "nickname": "서윤" },
  "source_count": 2,
  "votes": { "want": 2, "neutral": 1, "hard": 0, "voted": 3, "not_voted": 1 },
  "my_vote": null,
  "confirmed_at": null,
  "created_at": "2026-12-01T10:06:00Z"
}
```

### 6.14 CandidateDetail

CandidateSummary의 모든 필드에 다음 필드를 더한다.

```json
{
  "sources": [
    {
      "share_id": "5d0e…",
      "source_type": "INSTAGRAM",
      "source_url": "https://www.instagram.com/p/XXXXXXXX/",
      "meta_title": null,
      "shared_by": { "user_id": "2b6f…", "nickname": "서윤" },
      "created_at": "2026-12-01T10:05:00Z"
    }
  ],
  "hard_reasons": [ { "reason": "DIET", "count": 1 } ],
  "hard_memos": [ { "reason": "DIET", "memo": "회는 못 먹어요" } ]
}
```

- `sources`: 이 후보로 확정된 공유 항목(출처)이다. 등록순이다.
- `hard_reasons`: '어려워요' 사유별 인원이다. 인원이 많은 순이다.
- `hard_memos`: '어려워요' 메모다. 작성자는 싣지 않는다(D16). 메모가 없는 의사 표시는 빠진다.
  작성 시각·작성 순서 등 작성자를 추측할 수 있는 기준은 정렬에 쓰지 않는다(D16).

### 6.15 ResultItem, Results

```json
{
  "member_count": 4,
  "agreeable": [
    { "candidate_id": "c3a0…", "name": "○○커피 해운대점", "categories": ["CAFE"], "status": "ACTIVE",
      "want": 2, "neutral": 1, "hard": 0, "voted": 3, "not_voted": 1, "hard_reasons": [] }
  ],
  "needs_discussion": [
    { "candidate_id": "77b2…", "name": "○○횟집", "categories": ["FOOD"], "status": "ACTIVE",
      "want": 3, "neutral": 0, "hard": 1, "voted": 4, "not_voted": 0,
      "hard_reasons": [ { "reason": "DIET", "count": 1 } ] }
  ],
  "low_interest": []
}
```

묶음 규칙과 정렬은 9장을 따른다. CONFIRMED 후보도 묶음에 들어가고 `status`로 구분한다.

### 6.16 DecisionGroup

```json
{
  "groups": [
    {
      "category": "CAFE",
      "candidates": [
        {
          "candidate_id": "c3a0…",
          "name": "○○커피 해운대점",
          "categories": ["CAFE", "SHOP"],
          "address": "부산 해운대구 ○○동 00-0",
          "road_address": "부산 해운대구 ○○로 00",
          "place_url": "https://place.map.kakao.com/12345678",
          "sources": [ { "source_type": "INSTAGRAM", "source_url": "https://www.instagram.com/p/XXXXXXXX/" } ],
          "confirmed_at": "2026-12-02T09:00:00Z"
        }
      ]
    }
  ]
}
```

후보는 첫 범주(`categories[0]`) 묶음에만 나온다(D17). 묶음은 `Category` 순서이고, 후보가 없는 묶음은 빠진다. 묶음 안에서는 확정한 순서다.

### 6.17 Comment(Should)

```json
{
  "comment_id": "e81f…",
  "candidate_id": "c3a0…",
  "author": { "user_id": "2b6f…", "nickname": "서윤" },
  "body": "오픈 시간 맞춰 가요",
  "created_at": "2026-12-01T12:00:00Z"
}
```

## 7. 엔드포인트 상세

요청 필드 표의 "필수" 열에서 O는 필수, X는 선택이다. 표에 없는 필드는 무시한다.

### 7.1 `GET /health`

응답 200 `{ "status": "ok" }`. 인증이 필요 없다.

### 7.2 `GET /i/{invite_token}`

초대 링크를 연 사람에게 보여 주는 HTML 페이지다. 인증이 필요 없다.

- 유효한 토큰이면 200 HTML이다. 페이지는 `vamos://join/{invite_token}`으로 앱을 열고, 앱이 없으면 설치 안내와 "앱에서 열기" 버튼을 보여 준다.
- 만료·재발급·없는 토큰이면 410 HTML로 "만료된 초대예요"를 보여 준다.

### 7.3 `POST /v1/devices`

요청 본문은 없다. 응답 201:

```json
{ "user_id": "2b6f…", "device_token": "Xk9…" }
```

`device_token`은 256비트 난수를 base64url로 쓴 값이다. 서버는 해시만 저장한다. 앱은 기기 보안 저장소에 보관한다.

오류: 429 `RATE_LIMITED`(클라이언트 주소마다, IPv6는 /64마다 최근 1시간에 10회 초과, D49). `Retry-After`(초) 뒤에 다시 등록한다.

### 7.4 `GET /v1/regions`

응답 200 `{ "regions": [Region] }`. 표시 순서대로 준다.

### 7.5 `POST /v1/trips`

| 필드 | 타입 | 필수 | 규칙 |
|---|---|---|---|
| `name` | string | O | 1~30자, 제어 문자(U+0000~U+001F, U+007F) 금지. 앞뒤의 공백·개행·탭은 지운 뒤 검사한다(아래 "제어 문자 금지"도 같다) |
| `region_code` | string | X | `GET /v1/regions`의 코드. 목록에 없는 코드는 422 `INVALID_INPUT` |
| `region_name` | string | O | 1~30자, 제어 문자 금지. 목록에서 고르면 그 지역 이름을 보낸다. `region_code`가 있는데 이름이 다르면 422 `INVALID_INPUT`(`field`: `region_name`) |
| `start_date` | date | X | |
| `end_date` | date | X | `start_date`가 있으면 그보다 같거나 늦다 |
| `nickname` | string | O | 방장 닉네임, 2~12자, 제어 문자 금지 |

응답 201 `{ "trip": Trip, "invite": Invite }`. 요청자는 HOST 멤버가 된다. 초대는 생성 후 30일 동안 유효하다.

오류: 422 `INVALID_INPUT`.

### 7.6 `GET /v1/trips`

응답 200 `{ "trips": [TripSummary] }`. 내가 멤버인 여행방을 최근 생성순으로 준다.

### 7.7 `GET /v1/trips/{trip_id}`

응답 200 Trip. 오류: 404 `NOT_FOUND`, 403 `NOT_A_MEMBER`.

### 7.8 `POST /v1/trips/{trip_id}/invite`

요청 본문은 없다. 새 토큰을 만들고 이전 토큰은 무효로 한다. 응답 200 Invite.

오류: 404 `NOT_FOUND`, 403 `NOT_A_MEMBER`, 403 `HOST_ONLY`.

### 7.9 `POST /v1/invites/{invite_token}/join`

| 필드 | 타입 | 필수 | 규칙 |
|---|---|---|---|
| `nickname` | string | O | 2~12자, 제어 문자 금지, 여행방 안에서 유일 |

- 새로 참여하면 201 Trip이다.
- 이미 멤버면 200 Trip이다. 닉네임은 바꾸지 않는다.

오류: 410 `INVITE_EXPIRED`(만료·재발급·없는 토큰), 422 `INVALID_INPUT`(길이·제어 문자), 409 `NICKNAME_TAKEN`.

### 7.10 `POST /v1/trips/{trip_id}/shares`

외부 호출 없이 저장만 한다(NFR-002, 목표 2초).

| 필드 | 타입 | 필수 | 규칙 |
|---|---|---|---|
| `client_request_id` | string | O | 앱이 임시 보관함 항목마다 한 번 만든 UUID. 재전송에도 같은 값을 보낸다(D22) |
| `url` | string \| null | X | http/https 절대 주소, 2048자 이하. 어기면 400 `INVALID_URL` |
| `text` | string \| null | X | 공유 텍스트 또는 직접 입력한 장소명, 2000자 이하 |

```json
{ "client_request_id": "0f8e…", "url": "https://www.instagram.com/p/XXXXXXXX/", "text": null }
```

- `url`과 `text`가 모두 비면 422 `INVALID_INPUT`이다.
- `url`이 없으면 `text`에서 첫 http/https 링크를 찾아 `source_url`로 쓴다.
- 링크가 하나도 없으면 `source_type`은 `OTHER`이고, 해석 때 `text`로 검색어를 만든다(7.13).

서버는 다음 순서로 기존 항목을 찾는다(D22).

1. 같은 여행방에 같은 `client_request_id`로 만든 항목이 있으면 그 항목을 200으로 돌려준다. 응답을 받지 못한 앱의 재전송이므로 `duplicate`는 false다.
2. 정규화한 링크가 같은 항목(DISCARDED 제외)이 있으면 새로 만들지 않고 그 항목을 200으로 돌려준다. `duplicate`는 true다. 두 요청이 같은 링크를 동시에 처음 저장해도 항목은 하나다.
3. 둘 다 없으면 새로 만든다.

링크 없이 같은 장소명을 따로 두 번 공유하면 `client_request_id`가 달라 항목도 두 개다.

응답: 새 항목이면 201, 기존 항목이면 200이다. 본문은 Share에 `duplicate`(boolean) 필드를 더한 것이다.

앱은 응답 항목의 `status`로 다음 화면을 정한다. CONFIRMED면 이미 후보가 된 링크다. "이미 후보에 있어요"를 보여 주고 `candidate_id`의 후보 상세(S8)로 안내한다. 그 밖의 상태면 그 항목으로 장소 확인(S6)을 이어 간다(설계서 15장 데이터 오류).

오류: 400 `INVALID_URL`, 422 `INVALID_INPUT`, 404 `NOT_FOUND`, 403 `NOT_A_MEMBER`.

### 7.11 `GET /v1/trips/{trip_id}/shares`

| 쿼리 | 규칙 |
|---|---|
| `status` | `ShareStatus`. 여러 번 줄 수 있다(`?status=RECEIVED&status=NEEDS_INPUT`). 없으면 DISCARDED를 뺀 전체 |

응답 200 `{ "shares": [Share] }`. 최근 생성순이다. 앱의 미확인 목록은 `RECEIVED`, `NEEDS_CONFIRMATION`, `NEEDS_INPUT`을 요청한다(D18).

오류: 422 `INVALID_INPUT`(허용값 밖의 `status`), 404, 403.

### 7.12 `POST /v1/shares/{share_id}/discard`

요청 본문은 없다. 응답 200 Share(status DISCARDED). 이미 DISCARDED면 그대로 200이다.

오류: 409 `INVALID_STATE`(CONFIRMED), 404, 403.

### 7.13 `POST /v1/shares/{share_id}/resolve`

| 쿼리 | 규칙 |
|---|---|
| `mode` | `rule`(기본) 또는 `ai`(Should, FR-007). `ai`는 아래 AI 재해석 규칙을 따른다 |

처리 순서: 출처 판별 → 지도 앱 텍스트 해석 → 공개 메타데이터 조회(3초) → 규칙 기반 단서 추출 → 여행 지역 범위 장소 검색.

- 출처가 `INSTAGRAM`이나 `NAVER_BLOG`이면 메타데이터를 조회하지 않고 공유 텍스트에서만 단서를 찾는다. `meta_title`은 `null`이다(D51).

- 응답 200 ResolveResult다. 장소를 찾지 못한 것은 오류가 아니다. NEEDS_INPUT과 `fail_reason`으로 알린다.
- 시간 예산은 5초다(NFR-001). 넘으면 NEEDS_INPUT(`EXTERNAL_TIMEOUT`)으로 응답한다.
- 허용 상태: RECEIVED, NEEDS_INPUT, NEEDS_CONFIRMATION(다시 해석 가능).

검색어는 1~100자다. 재검색(7.14)과 확정(7.15)의 `query`와 같은 규칙이다(D23).

- 링크가 없고 `text`가 100자 이하면 `text`를 그대로 검색어로 쓴다. 직접 입력한 장소명이다(FR-002).
- 그 밖에는 단서로 검색어를 만들고, 100자를 넘으면 앞 100자를 쓴다. 링크 없는 100자 초과 `text`는 공유 텍스트로 보고 단서를 찾는다. 단서가 없으면 검색하지 않고 NEEDS_INPUT(`NO_CLUE`)이다.
- 지역 조건은 검색어와 따로 적용한다. 해석·재검색·확정은 같은 검색어에 같은 지역 조건을 쓴다.

AI 재해석(`mode=ai`)은 규칙 기반 단서 추출 대신 LLM으로 단서를 뽑고, 그 단서로 같은 방식으로 검색한다. 시간 예산은 8초다(NFR-001). 결과를 1개 이상 찾았을 때만 공유 항목을 바꾸고, 그 밖에는 규칙 기반 결과를 그대로 둔다(설계서 15장, D25).

| 경우 | 응답 | 공유 항목 |
|---|---|---|
| LLM 단서로 찾은 결과가 1~5개 | 200 ResolveResult(NEEDS_CONFIRMATION) | LLM 단서와 NEEDS_CONFIRMATION으로 바뀐다 |
| LLM을 쓸 수 없음, 거부, 스키마 불일치, 8초 초과, 단서 없음, 결과 없음, 장소 검색 실패 | 422 `AI_NO_RESULT` | 바뀌지 않는다. 상태·단서·`fail_reason`이 그대로다 |

예: 규칙 기반 해석으로 결과 2개를 받은 항목(NEEDS_CONFIRMATION)에서 AI 재해석이 8초를 넘기면 422 `AI_NO_RESULT`다. 항목은 NEEDS_CONFIRMATION 그대로다. 앱은 보여 주던 결과 2개를 그대로 두고 "AI도 찾지 못했어요. 직접 검색해 주세요"와 검색어 입력을 안내한다.

오류: 422 `AI_NO_RESULT`(`mode=ai`), 409 `INVALID_STATE`, 429 `RATE_LIMITED`, 404, 403.

### 7.14 `POST /v1/shares/{share_id}/search`

| 필드 | 타입 | 필수 | 규칙 |
|---|---|---|---|
| `query` | string | O | 1~100자 |

여행 지역 범위에서 다시 검색한다. 응답 200 ResolveResult다. 결과가 있으면 NEEDS_CONFIRMATION, 없으면 NEEDS_INPUT(`NO_RESULT`)이다. `clues`는 저장된 단서를 그대로 준다.

허용 상태: RECEIVED, NEEDS_INPUT, NEEDS_CONFIRMATION.

오류: 503 `EXTERNAL_UNAVAILABLE`(외부 장애, 상태는 바꾸지 않음), 409 `INVALID_STATE`, 429 `RATE_LIMITED`, 422 `INVALID_INPUT`, 404, 403.

### 7.15 `POST /v1/shares/{share_id}/confirm`

| 필드 | 타입 | 필수 | 규칙 |
|---|---|---|---|
| `provider` | Provider | O | `KAKAO` |
| `provider_place_id` | string | O | 앞뒤 공백을 지운 뒤 1~40자. NUL 문자(U+0000) 금지 |
| `query` | string | O | 앞뒤 공백을 지운 뒤 1~100자. NUL 문자 금지. 이 장소를 찾은 ResolveResult의 `query` |
| `categories` | Category[] | X | 1~3개, 중복 없음. 생략하거나 `null`이면 고른 장소의 `category_hint`. 배열이 아니면 422 `INVALID_INPUT`, 0개·4개 이상·중복·허용값 밖이면 422 `INVALID_CATEGORY`(`field`는 `categories`) |
| `reason` | string \| null | X | 추천 이유. 앞뒤 공백을 지운 뒤 200자 이하, NUL 문자 금지. 공백만 있으면 `null`로 저장 |

길이를 넘거나 NUL 문자가 있으면 422 `INVALID_INPUT`이다.

서버는 `query`로 여행 지역 범위를 다시 검색해 `provider_place_id`를 찾는다(D14). 캐시는 제공자가 허용할 때 우선 조회하며 Kakao Local은 실시간으로 조회한다(D33).

찾은 장소는 Place로 저장한다. 같은 `provider`와 `provider_place_id`의 Place가 있으면 그 행을 쓴다. 필드별 저장 조건은 설계서 13.2와 [D45](decisions.md#d45-place-저장-조건과-장소-확정-처리)를 따른다.

- 식별·연결 필드(`provider`, `provider_place_id`, `place_url`)는 카카오맵 연결 목적으로 영구 보관한다.
- 표시·위치·분류 필드(`name`, `address`, `road_address`, `lat`, `lng`, `category_group_code`)는 운영 환경에서 이용 권한을 확보한 범위(Q-04에서 카카오 계약·승인 확인) 또는 독립 데이터 출처에서 가져온 값만 영구 저장한다. 그 전까지 저장 경로는 fake 장소 검색 데이터로만 검증한다. 서버는 Kakao Local 응답으로 새 Place를 만들어야 하면 503 `EXTERNAL_UNAVAILABLE`을 반환하고 공유 항목을 바꾸지 않는다. 같은 장소의 Place가 이미 있으면 확정한다.

- 이 여행방에 같은 장소의 후보가 없으면 후보를 만든다. 응답 201.
- 이미 있으면 기존 후보에 이 공유 항목을 출처로 더한다. 응답 200이다. 이때 요청의 `categories`와 `reason`은 쓰지 않는다. 바꾸려면 `PATCH /v1/candidates/{candidate_id}`를 쓴다.
- 두 요청이 같은 장소를 동시에 확정해도 후보는 하나다(유니크 충돌을 병합으로 처리).
- `source_count`는 응답 시점에 그 후보를 가리키는 CONFIRMED 공유 항목 수다. 같은 후보에 대한 병합은 후보 행 잠금으로 줄 세우므로, 동시에 병합해도 응답 값은 요청마다 1씩 늘어난다(예: 기존 출처 1개에 두 요청이 병합하면 2와 3).

```json
{ "candidate_id": "c3a0…", "merged": false, "source_count": 1 }
```

허용 상태: NEEDS_CONFIRMATION. 확정 후 공유 항목은 CONFIRMED다.

오류: 422 `INVALID_CATEGORY`, 422 `INVALID_INPUT`, 422 `PLACE_NOT_FOUND`, 503 `EXTERNAL_UNAVAILABLE`, 429 `RATE_LIMITED`, 409 `INVALID_STATE`, 404, 403.

### 7.16 `GET /v1/trips/{trip_id}/candidates`

| 쿼리 | 규칙 |
|---|---|
| `category` | `Category`. 범주 중 하나라도 같으면 포함한다. 허용값 밖이면 422 `INVALID_CATEGORY` |
| `sort` | `votes`(기본, 투표순) 또는 `created`(등록순). 정렬 기준은 9장 |

응답 200 `{ "candidates": [CandidateSummary] }`. ACTIVE와 CONFIRMED 후보를 모두 준다.

오류: 422 `INVALID_CATEGORY`(허용값 밖의 `category`), 422 `INVALID_INPUT`(허용값 밖의 `sort`), 404, 403.

### 7.17 `GET /v1/candidates/{candidate_id}`

응답 200 CandidateDetail. 오류: 404, 403.

### 7.18 `PATCH /v1/candidates/{candidate_id}`

| 필드 | 타입 | 필수 | 규칙 |
|---|---|---|---|
| `categories` | Category[] | X | 1~3개, 중복 없음. `null`은 422 `INVALID_CATEGORY` |
| `reason` | string \| null | X | 200자 이하. `null`이면 지운다 |

보내지 않은 필드는 바꾸지 않는다. 둘 다 보내지 않으면 422 `INVALID_INPUT`이다. 확정된 후보도 고칠 수 있다. 응답 200 CandidateSummary.

| 요청 본문 | 결과 |
|---|---|
| `{ "categories": ["CAFE", "SHOP"] }` | 범주만 바꾼다. 추천 이유는 그대로다 |
| `{ "reason": "바다 보이는 루프탑" }` | 추천 이유만 바꾼다 |
| `{ "reason": null }` | 추천 이유를 지운다 |

오류: 422 `INVALID_CATEGORY`, 422 `INVALID_INPUT`, 404, 403.

### 7.19 `PUT /v1/candidates/{candidate_id}/vote`

| 필드 | 타입 | 필수 | 규칙 |
|---|---|---|---|
| `choice` | Choice | O | |
| `hard_reason` | HardReason \| null | 조건부 | `choice`가 HARD면 필수(생략·`null`이면 422 `HARD_REASON_REQUIRED`). 아니면 생략하거나 `null` |
| `memo` | string \| null | X | `choice`가 HARD일 때만 값을 둔다. 앞뒤 공백을 지운 뒤 100자 이하. 공백만 있으면 `null`과 같다 |

`choice`가 HARD가 아닌데 `hard_reason`이나 `memo`에 값이 있으면 422 `INVALID_INPUT`이다. 생략, `null`, 공백만 있는 `memo`는 괜찮다. PUT은 의사 표시 전체를 새로 쓰므로 생략한 `memo`는 지워진다. 한 사람은 후보마다 의사 하나를 가진다. 다시 보내면 바꾼다.

요청 예는 `{ "choice": "WANT" }`와 `{ "choice": "HARD", "hard_reason": "DIET", "memo": "회는 못 먹어요" }`다. 응답 200:

```json
{
  "candidate_id": "c3a0…",
  "choice": "HARD",
  "hard_reason": "DIET",
  "memo": "회는 못 먹어요",
  "votes": { "want": 2, "neutral": 1, "hard": 1, "voted": 4, "not_voted": 0 }
}
```

오류: 409 `CANDIDATE_LOCKED`(CONFIRMED 후보), 422, 404, 403.

### 7.20 `GET /v1/trips/{trip_id}/results`

응답 200 Results(6.15). 오류: 404, 403.

### 7.21 `POST /v1/candidates/{candidate_id}/confirm`, `DELETE /v1/candidates/{candidate_id}/confirm`

요청 본문은 없다. POST는 후보를 CONFIRMED로, DELETE는 ACTIVE로 바꾼다. 이미 그 상태면 그대로 200이다. 응답 200 CandidateSummary.

미투표자나 '어려워요'가 있는 후보의 확인 대화상자는 앱이 띄운다. 서버는 묶음과 관계없이 확정한다(설계서 10.3).

오류: 403 `HOST_ONLY`, 404, 403 `NOT_A_MEMBER`.

### 7.22 `GET /v1/trips/{trip_id}/decisions`

응답 200 DecisionGroup(6.16). 오류: 404, 403.

### 7.23 `POST /v1/trips/{trip_id}/screenshots` (Should)

`multipart/form-data`의 `image` 필드 하나다. JPG 또는 PNG, 10MB 이하다.

서버는 글자를 인식해 단서를 뽑고 검색한 뒤, `source_type`이 SCREENSHOT인 공유 항목을 만든다. 원본 이미지와 인식한 글자는 저장하지 않고 단서만 남긴다(설계서 16.2). 경우별 응답은 다음과 같다(D27).

| 경우 | 응답 | 공유 항목 |
|---|---|---|
| 단서로 찾은 결과가 1~5개 | 201 ResolveResult(NEEDS_CONFIRMATION) | 만든다 |
| 글자나 단서가 없음 | 201 ResolveResult(NEEDS_INPUT, `NO_CLUE`) | 만든다. 앱은 S6의 검색어 입력으로 직접 검색을 안내한다(US-06) |
| 단서는 있지만 결과가 없거나 장소 검색이 실패함 | 201 ResolveResult(NEEDS_INPUT, `NO_RESULT` 또는 `EXTERNAL_TIMEOUT`) | 만들고 단서를 남긴다 |
| 글자 인식 서비스의 시간 초과·오류 | 503 `EXTERNAL_UNAVAILABLE` | 만들지 않는다. 앱은 같은 이미지를 다시 올리거나 장소명을 입력하게 안내한다 |
| 형식·용량 오류, 호출 제한 초과 | 422 `INVALID_IMAGE`, 429 `RATE_LIMITED` | 만들지 않는다 |

오류: 422 `INVALID_IMAGE`, 503 `EXTERNAL_UNAVAILABLE`, 429 `RATE_LIMITED`, 404, 403.

### 7.24 `POST /v1/candidates/{candidate_id}/comments`, `GET /v1/candidates/{candidate_id}/comments` (Should)

| 필드 | 타입 | 필수 | 규칙 |
|---|---|---|---|
| `body` | string | O | 1~300자 |

POST 응답 201 Comment. GET 응답 200 `{ "comments": [Comment] }`, 작성순이다.

오류: 422 `INVALID_INPUT`, 404, 403.

## 8. 상태 전이

### 8.1 공유 항목(SharedItem)

| 현재 상태 | resolve | search | confirm | discard |
|---|---|---|---|---|
| RECEIVED | → NEEDS_CONFIRMATION 또는 NEEDS_INPUT | → NEEDS_CONFIRMATION 또는 NEEDS_INPUT | 409 | → DISCARDED |
| NEEDS_INPUT | → NEEDS_CONFIRMATION 또는 NEEDS_INPUT | → NEEDS_CONFIRMATION 또는 NEEDS_INPUT | 409 | → DISCARDED |
| NEEDS_CONFIRMATION | → NEEDS_CONFIRMATION 또는 NEEDS_INPUT | → NEEDS_CONFIRMATION 또는 NEEDS_INPUT | → CONFIRMED | → DISCARDED |
| CONFIRMED | 409 | 409 | 409 | 409 |
| DISCARDED | 409 | 409 | 409 | 200(변화 없음) |

409는 `INVALID_STATE`다. 재검색이 외부 장애로 실패하면(503) 상태를 바꾸지 않는다.

### 8.2 후보(Candidate)

| 현재 상태 | 방장 확정(POST) | 확정 취소(DELETE) | 의사 표시(PUT vote) |
|---|---|---|---|
| ACTIVE | → CONFIRMED | 200(변화 없음) | 허용 |
| CONFIRMED | 200(변화 없음) | → ACTIVE | 409 `CANDIDATE_LOCKED` |

## 9. 집계와 정렬 규칙

설계서 10.3을 따른다.

| 묶음 | 필드 | 조건 |
|---|---|---|
| 합의 가능 | `agreeable` | 어려워요 0명, 가고 싶어요 1명 이상 |
| 조율 필요 | `needs_discussion` | 어려워요 1명 이상 |
| 관심 낮음 | `low_interest` | 가고 싶어요 0명, 어려워요 0명(아무도 의사를 밝히지 않은 후보 포함) |

| 정렬 | 기준 |
|---|---|
| 집계 묶음 안, 후보 목록 `sort=votes` | 가고 싶어요 많은 순 → 상관없어요 많은 순 → 먼저 등록한 순 |
| 후보 목록 `sort=created` | 먼저 등록한 순 |

'합의 가능'은 의사를 밝힌 사람 중 어려운 사람이 없다는 뜻이다. 미투표자가 있으면 전원 합의가 아니므로 `not_voted`를 함께 보여 준다(TC-21).

## 10. 계약 변경 절차

1. 계약을 바꿔야 하면 이 문서를 먼저 고친다. 서버나 앱 구현과 같은 PR이어도 된다.
2. 변경 이유가 결정에 해당하면 [decisions.md](decisions.md)에 기록한다.
3. 반대편 레인(앱 또는 서버)에 영향이 있으면 PR 본문의 리뷰 포인트에 적는다.
4. 이미 구현된 필드를 지우거나 의미를 바꾸는 변경은 피하고, 필드를 더하는 방식을 먼저 검토한다.
