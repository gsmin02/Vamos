# 테스트 케이스 대응표

설계서 18.2의 테스트 케이스 TC-01~TC-21과 그 케이스를 확인하는 실제 테스트의 대응표다(Q-02). 서버 테스트는 `server/tests/`, 앱 테스트는 `app/src/__tests__/` 아래 파일이다. 서버는 `파일::함수`, 앱은 `파일`과 `it` 설명으로 적는다. 매개변수로 여러 경우를 도는 테스트는 함수 이름만 적는다.

TC-19는 Should인 X-01(AI로 다시 찾기)의 케이스다. X-01은 확장 범위 제외([D52](decisions.md#d52-확장m5-범위-제외))로 이번 MVP에서 하지 않으므로, 이 행에는 LLM 연동이 없는 상태의 확인 테스트만 적는다.

## 대응표

| ID | 구분 | 입력 → 기대 결과(요약) | 서버 테스트 | 앱 테스트 |
|---|---|---|---|---|
| TC-01 | 정상 | 카카오맵 공유 텍스트 → ID가 같은 장소가 1순위 | `test_resolve.py::test_kakao_map_share_puts_place_with_same_id_first`, `test_resolve.py::test_kakao_map_link_puts_place_with_same_id_first`, `test_resolve.py::test_place_with_same_id_beyond_fifth_result_comes_first` | - |
| TC-02 | 정상 | "📍○○커피 해운대점" → name=○○커피, branch=해운대점 | `test_clue_extractor.py::test_pin_phrase_gives_name_and_branch`, `test_resolve.py::test_resolve_searches_clue_in_trip_region` | - |
| TC-03 | 정상 | 두 사람이 같은 장소를 공유·확정 → 후보 1개, 출처 2개 | `test_confirm.py::test_same_place_from_two_members_merges_into_one_candidate`, `test_flow.py::test_must_flow_from_share_to_host_decision` | - |
| TC-04 | 정상 | 가고 싶어요 2, 상관없어요 1 → 합의 가능 | `test_decision_service.py::test_want_without_hard_is_agreeable`, `test_flow.py::test_must_flow_from_share_to_host_decision` | `results-screen.test.tsx` "합의 가능 → 조율 필요 → 관심 낮음 순서로 묶음을 보여 주고 관심 낮음은 접어 둔다" |
| TC-05 | 경계값 | 가고 싶어요 수가 같음 → 상관없어요 수, 등록 순서로 정렬 | `test_decision_service.py::test_groups_sort_by_want_then_neutral_then_created_at_then_id`, `test_decision_service.py::test_results_sort_each_group`, `test_candidates.py::test_list_sorts_votes_by_neutral_after_want` | - |
| TC-06 | 경계값 | 전원 상관없어요 → 관심 낮음 | `test_decision_service.py::test_all_members_neutral_is_low_interest`, `test_decision_service.py::test_only_neutral_or_no_votes_is_low_interest` | - |
| TC-07 | 경계값 | 가고 싶어요 3, 어려워요 1 → 조율 필요, 사유 표시 | `test_decision_service.py::test_any_hard_needs_discussion_with_reasons`, `test_flow.py::test_must_flow_from_share_to_host_decision` | `results-screen.test.tsx` "조율 필요 후보에 어려워요 인원·사유와 작성자 없는 메모를 보여 준다(D16)" |
| TC-08 | 경계값 | 범주 3개 / 4개 / 0개 → 저장 / 422 / 422 | `test_confirm.py::test_one_to_three_categories_are_saved_in_order`, `test_confirm.py::test_invalid_categories_are_rejected`, `test_candidates.py::test_patch_rejects_invalid_categories` | `place-confirm-screen.test.tsx` "범주는 고른 순서대로 1~3개이고, 추천 이유는 앞뒤 공백을 지워 보낸다", `candidate-detail-screen.test.tsx` "범주 0개와 4개, 추천 이유 201 코드 포인트를 막고 공백을 뺀 200개는 저장한다" |
| TC-09 | 경계값 | 추천 이유 200자 / 201자 → 저장 / 422 | `test_confirm.py::test_reason_up_to_200_characters_is_saved`, `test_confirm.py::test_invalid_input_is_rejected`, `test_candidates.py::test_patch_rejects_invalid_input` | `place-confirm-screen.test.tsx` "추천 이유는 코드 포인트 200자까지 저장하고 201자면 막는다", `candidate-detail-screen.test.tsx` "범주 0개와 4개, 추천 이유 201 코드 포인트를 막고 공백을 뺀 200개는 저장한다" |
| TC-10 | 경계값 | 닉네임 1자 / 2자 / 12자 / 13자 → 422 / 저장 / 저장 / 422 | `test_invites.py::test_join_nickname_length`, `test_trips.py::test_trip_text_boundaries` | `join-screen.test.tsx` "닉네임이 %s이면 요청하지 않고 입력란에 규칙을 안내한다(TC-10)", "닉네임이 %s이면 참여를 요청한다(TC-10)" |
| TC-11 | 예외 | URL이 아닌 글자 → 400 `INVALID_URL`, 장소명 검색 안내 | `test_shares.py::test_share_rejects_url_that_is_not_link` | `share-screen.test.tsx` "INVALID_URL이면 장소명 검색을 안내하고, 입력한 글자를 장소명으로 옮겨 저장할 수 있다 (TC-11)", `share-menu-screen.test.tsx` "받은 글을 고쳐 링크 탭에 hello를 넣으면 붙여넣기처럼 url로 보낸다 (TC-11)" |
| TC-12 | 예외 | 메타데이터 조회 3초 초과 → 공유 항목 유지, NEEDS_INPUT | `test_resolve.py::test_resolve_without_metadata_and_text_clue_needs_input`, `test_resolve.py::test_resolve_continues_with_text_clue_without_metadata`, `test_resolve.py::test_map_share_text_finds_place_when_metadata_times_out`, `test_link_fetcher.py::test_timeout_includes_dns_wait`, `test_flow.py::test_must_flow_from_share_to_host_decision` | - |
| TC-13 | 예외 | 장소 검색 API 429 → 1회 재시도 후 NEEDS_INPUT | `test_place_search.py::test_kakao_retries_transient_failure_once`, `test_resolve.py::test_place_search_failure_needs_input_and_keeps_share` | - |
| TC-14 | 예외 | 어려워요 + 사유 없음 → 422 `HARD_REASON_REQUIRED` | `test_votes.py::test_vote_rejects_invalid_input`, `test_flow.py::test_must_flow_from_share_to_host_decision` | `candidate-detail-screen.test.tsx` "어려워요에 사유가 없으면 저장을 막고 선택을 안내한다" |
| TC-15 | 예외 | 확정된 후보의 의사 변경 → 409 `CANDIDATE_LOCKED` | `test_decisions.py::test_confirm_locks_votes_and_unconfirm_unlocks_them`, `test_votes.py::test_vote_error_precedence`, `test_flow.py::test_must_flow_from_share_to_host_decision` | `candidate-detail-screen.test.tsx` "확정 후보에서는 의사 표시를 잠그고 범주와 추천 이유는 수정할 수 있다", "투표 도중 후보가 확정되면 409 안내를 표시하고 다시 저장하지 않는다" |
| TC-16 | 예외 | 일행이 확정 시도 → 403 `HOST_ONLY` | `test_decisions.py::test_member_cannot_confirm_or_unconfirm`, `test_permissions.py::test_member_cannot_use_host_only_endpoint`, `test_flow.py::test_must_flow_from_share_to_host_decision` | `results-screen.test.tsx` "일행에게는 확정·확정 취소 버튼을 숨긴다" |
| TC-17 | 예외 | 비멤버가 후보 목록 조회 → 403 `NOT_A_MEMBER` | `test_permissions.py::test_non_member_is_forbidden`, `test_candidates.py::test_list_error_precedence` | - |
| TC-18 | 예외 | `http://127.0.0.1`, `http://169.254.169.254` 링크 → 조회 차단, NEEDS_INPUT | `test_link_fetcher.py::test_blocks_internal_ip_link_tc18`, `test_resolve.py::test_resolve_without_metadata_and_text_clue_needs_input` | - |
| TC-19 | 예외 | LLM 응답이 스키마 불일치 → 규칙 기반 단서 유지 | 범위 제외(X-01, D52). LLM 없는 확인만: `test_resolve.py::test_ai_mode_without_llm_keeps_share` | - |
| TC-20 | 예외 | 만료된 초대 링크 → 410 `INVITE_EXPIRED` | `test_invites.py::test_join_after_expiry`, `test_invites.py::test_join_with_reissued_token`, `test_invites.py::test_join_with_unknown_token`, `test_invites.py::test_invite_page_expired` | `join-screen.test.tsx` "만료된 초대(410)면 \"만료된 초대예요\"를 보여 주고 입력란을 닫는다(TC-20)" |
| TC-21 | 경계값 | 4명 중 1명만 가고 싶어요, 3명 미투표 → 합의 가능, 미투표 3명 표시, 확정 시 확인 대화상자 | `test_decision_service.py::test_one_want_of_four_members_is_agreeable_with_three_not_voted` | `results-screen.test.tsx` "모든 후보에 참여 현황과 미투표 인원을 보여 준다(TC-21)", "미투표자가 있는 합의 가능 후보는 확인 대화상자에서 확인해야 확정한다(TC-21)" |

## TC-19와 X-01

| 구분 | 테스트 | 확인하는 것 |
|---|---|---|
| 현재(규칙 기반, AI 미구현) | `test_resolve.py::test_ai_mode_without_llm_keeps_share` | LLM을 쓸 수 없을 때 `?mode=ai`가 422 `AI_NO_RESULT`이고, 규칙 기반 결과의 상태·단서·`fail_reason`이 그대로다(api.md 7.13, D25) |
| X-01(범위 제외, D52) | 없음. X-01을 다시 시작하면 추가하고 이 행을 채운다 | fake LLM 어댑터가 스키마에 맞지 않는 응답을 주면 422 `AI_NO_RESULT`이고 규칙 기반 단서가 그대로다. 거부·8초 초과·결과 없음도 같은 경로다(README X-01) |

## 통합·권한 테스트

| 파일 | 확인하는 것 |
|---|---|
| `server/tests/test_flow.py` | 여행방 생성 → 4인 참여 → 공유(중복 포함) → 해석·재검색 → 장소 확정(중복 통합 포함) → 의사 표시·변경 → 집계 결과 → 방장 확정·확정 취소 → 확정 목록을 한 테스트로 진행한다. 링크 메타데이터 조회와 장소 검색은 fake다(설계서 18.1 통합) |
| `server/tests/test_permissions.py` | Must의 인증 대상 엔드포인트 20개마다 토큰 없음·무효 401, 비멤버 403 `NOT_A_MEMBER`, 일행의 방장 전용 기능 403 `HOST_ONLY`와 허용된 사용자의 성공을 표로 확인한다. 공개 엔드포인트 3개는 인증 검사를 하지 않는지 따로 확인하고, 두 표가 앱에 등록된 경로와 같은지 검사한다(NFR-005, api.md 2·5장) |
