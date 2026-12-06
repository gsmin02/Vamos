# Q-03 링크 테스트 세트 측정

[설계서 2.5 성공 기준](design.md#25-성공-기준)과 NFR-001에 따라 출처별 상위 5개 매칭률(Top-5 match rate)과 공유 저장·기본 해석 응답 시간의 95번째 백분위수(p95)를 측정합니다.

## 테스트 세트

기본 세트는 공개 서비스의 URL 형식을 본뜬 합성 링크 30건입니다. 장소명과 주소도 합성 예시이며 개인 계정 식별자와 인증 정보는 사용하지 않습니다.

| 출처 | 건수 | 표본 |
| --- | ---: | --- |
| `MAP_APP` | 5 | `place.map.kakao.com`, `map.kakao.com/link/map`, `naver.me`, `map.naver.com`, `kko.to` 각 1건 |
| `BLOG` | 10 | 네이버 블로그 형식 |
| `INSTAGRAM` | 15 | 인스타그램 게시물 형식 |

API가 반환한 출처를 기준으로 집계합니다. 지도 앱 두 종류를 `MAP_APP`으로, `NAVER_BLOG`를 `BLOG`로 묶습니다. 상위 5개 결과에 기대한 Kakao 장소 ID가 있으면 적중입니다. ID가 생략된 경우 장소명과 주소 또는 도로명주소가 모두 일치하면 적중으로 셉니다. 이름과 주소를 비교할 때 공백과 대소문자 차이를 무시합니다. 결과가 없는 표본도 분모에 넣습니다.

각 표본에서 `POST /v1/trips/{trip_id}/shares`와 `POST /v1/shares/{share_id}/resolve`의 응답 시간을 각각 잽니다. p95는 오름차순으로 정렬한 응답 시간 중 `ceil(0.95 × 건수)`번째 값입니다(nearest rank). 30건에서는 29번째입니다.

## 실행

저장소의 `server/`에서 실행합니다. 두 모드 모두 임시 SQLite DB에 마이그레이션을 적용하고 FastAPI `TestClient`로 요청을 순차 실행합니다. 응답 시간은 각 요청의 전송부터 응답 수신까지이며, DB 준비와 기기·여행방 생성은 측정 구간에서 제외합니다.

```sh
uv sync --locked
uv run python scripts/measure_links.py --mode fake
uv run python scripts/measure_links.py --mode fake --output report.md
```

`fake`는 기본 모드입니다. 정해진 링크 메타데이터와 가짜 장소 검색 결과를 사용하며 네트워크와 외부 키가 필요 없습니다. `--output`을 생략하면 Markdown 보고서를 표준 출력(stdout)에 씁니다.

실측할 때는 개인 계정이나 비밀값이 들어 있지 않은 공개 장소 링크 30건을 준비합니다. `KAKAO_REST_API_KEY`를 환경 변수로 설정한 뒤 실행하면 실제 링크 메타데이터와 Kakao Local을 조회합니다. 환경 변수가 없거나 비어 있으면 오류와 함께 종료합니다.

```sh
uv run python scripts/measure_links.py --mode live --dataset public-links.json --output live-report.md
```

`--dataset`은 두 모드에서 쓸 수 있습니다. UTF-8 JSON 배열의 각 항목에 `url`, `expected_name`, `expected_address`를 넣습니다. Kakao 장소 ID를 확인했다면 `expected_place_id`를 문자열로, 공유 원문이 있으면 `text`를 넣습니다. 여행 지역은 서버의 지역 코드인 `region_code`로 지정하며 기본값은 `BUSAN`입니다. 같은 지역 안에서 정규화 URL이 중복되면 데이터셋을 거부합니다. 다음은 합성 예시입니다.

```json
[
  {
    "url": "https://blog.naver.com/vamos-fixture/1",
    "expected_name": "바모스커피 해운대점",
    "expected_address": "부산 해운대구 바모스로 11",
    "region_code": "BUSAN"
  }
]
```

## 오프라인 실행 결과

기본 합성 세트로 저장과 기본 해석을 각각 30건 완료했습니다. 상위 5개 적중은 전체 30/30, 지도 앱 5/5, 블로그 10/10, 인스타그램 15/15였습니다.

| 엔드포인트 | 드라이런 p95 (ms) | 실측 목표 (ms) |
| --- | ---: | ---: |
| 공유 저장 | 91.31 | 2,000 |
| 기본 해석 | 50.09 | 5,000 |

이 수치는 합성 응답으로 서버 파이프라인을 끝까지 실행한 오프라인 드라이런 결과입니다. 매칭률에는 정답을 바탕으로 준비한 가짜 장소 검색 결과가 사용됐고, 응답 시간에는 외부 API·네트워크 지연이 빠져 있습니다.

## 실측 대기 항목

- 공개 링크 30건과 `KAKAO_REST_API_KEY`가 준비되면 출처별 Top-5 매칭률과 저장·해석 p95를 기록합니다. 출처별 목표는 지도 앱 90%, 블로그 70%, 인스타그램 50%입니다.
- `kko.to` 최종 리다이렉트의 장소 ID 추출률을 측정합니다. 현재 링크 조회 결과에는 제목과 설명이 들어 있으므로, 최종 URL을 활용하는 후속 구현과 장소 ID가 확인된 공개 단축 링크 표본이 필요합니다. [D43](decisions.md#d43-기본-해석의-검색-순서시간-예산저장-절차)
- 실제 Kakao Local을 사용해 `_SEARCH_POOL` 동시 해석 부하를 측정합니다. 동시 요청 수를 늘려 16개 검색 스레드가 포화되는 구간의 해석 p95와 `EXTERNAL_TIMEOUT` 비율을 확인합니다. [D43](decisions.md#d43-기본-해석의-검색-순서시간-예산저장-절차)
