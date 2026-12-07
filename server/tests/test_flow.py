"""Must 흐름 통합 테스트(Q-02, 설계서 18.1 통합).

여행방 생성부터 방장 확정까지 한 테스트에서 API만으로 진행한다. 외부 API인 링크 메타데이터
조회(LinkMetadataFetcher)와 장소 검색(PlaceSearchProvider)은 fake로 바꾼다.
"""

from typing import Any
from uuid import uuid4

import httpx2
from fastapi import FastAPI
from fastapi.testclient import TestClient

from vamos.adapters.fake_place_search import FakePlaceSearchProvider
from vamos.api import shares
from vamos.resolver.link_fetcher import FetchFailure, LinkFetchError, LinkMetadata

INSTAGRAM = "https://www.instagram.com/p/VAMOS0001/"
NAVER_BLOG = "https://blog.naver.com/vamos/1"
COFFEE, GUKBAP, VIEWPOINT = "fake-1", "fake-2", "fake-3"  # FAKE_PLACES의 장소 ID
COFFEE_QUERY = "바모스커피 해운대점"


class StubLinkFetcher:
    """링크마다 정해 둔 메타데이터를 돌려주거나 조회 실패를 낸다. 조회한 링크를 기록한다."""

    def __init__(self, pages: dict[str, LinkMetadata | LinkFetchError]) -> None:
        self.pages = pages
        self.calls: list[str] = []

    def fetch(self, url: str) -> LinkMetadata:
        self.calls.append(url)
        page = self.pages[url]
        if isinstance(page, LinkFetchError):
            raise page
        return page


class Member:
    """기기 토큰 하나로 API를 부르는 여행방 사용자."""

    def __init__(self, client: TestClient) -> None:
        response = client.post("/v1/devices")
        assert response.status_code == 201
        self.client = client
        self.user_id: str = response.json()["user_id"]
        self.headers = {"Authorization": f"Bearer {response.json()['device_token']}"}

    def get(self, path: str) -> httpx2.Response:
        return self.client.get(path, headers=self.headers)

    def post(self, path: str, body: Any = None) -> httpx2.Response:
        return self.client.post(path, json=body, headers=self.headers)

    def put(self, path: str, body: Any) -> httpx2.Response:
        return self.client.put(path, json=body, headers=self.headers)

    def delete(self, path: str) -> httpx2.Response:
        return self.client.delete(path, headers=self.headers)

    def share(self, trip_id: str, **fields: Any) -> httpx2.Response:
        body = {"client_request_id": str(uuid4()), **fields}
        return self.post(f"/v1/trips/{trip_id}/shares", body)

    def confirm_place(
        self, share_id: str, place_id: str, query: str, **fields: Any
    ) -> httpx2.Response:
        body = {"provider": "KAKAO", "provider_place_id": place_id, "query": query, **fields}
        return self.post(f"/v1/shares/{share_id}/confirm", body)

    def vote(self, candidate_id: str, choice: str, **fields: Any) -> httpx2.Response:
        return self.put(f"/v1/candidates/{candidate_id}/vote", {"choice": choice, **fields})


def _error_code(response: httpx2.Response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def _place_ids(resolve_result: dict[str, Any]) -> list[str]:
    return [place["provider_place_id"] for place in resolve_result["suggestions"]]


def _result_rows(results: dict[str, Any], group: str) -> list[tuple[Any, ...]]:
    keys = ("candidate_id", "status", "want", "neutral", "hard", "not_voted", "hard_reasons")
    return [tuple(item[key] for key in keys) for item in results[group]]


def test_must_flow_from_share_to_host_decision(client: TestClient, app: FastAPI) -> None:
    link_fetcher = StubLinkFetcher(
        {
            INSTAGRAM: LinkMetadata(title="해운대 여행", description=f"📍{COFFEE_QUERY} 오션뷰"),
            NAVER_BLOG: LinkFetchError(FetchFailure.TIMEOUT),
        }
    )
    app.dependency_overrides[shares.get_link_fetcher] = lambda: link_fetcher
    app.dependency_overrides[shares.get_place_search] = lambda: FakePlaceSearchProvider()

    # 1. 방장이 여행방을 만들고, 일행 3명이 초대 링크로 닉네임을 정해 참여한다.
    host, minjun, jiho, haeun = (Member(client) for _ in range(4))
    created = host.post(
        "/v1/trips",
        {"name": "부산 2박 3일", "region_code": "BUSAN", "region_name": "부산", "nickname": "서윤"},
    )
    assert created.status_code == 201
    trip_id = created.json()["trip"]["trip_id"]
    token = created.json()["invite"]["token"]
    assert client.get(f"/i/{token}").status_code == 200
    for member, nickname in ((minjun, "민준"), (jiho, "지호"), (haeun, "하은")):
        joined = member.post(f"/v1/invites/{token}/join", {"nickname": nickname})
        assert (joined.status_code, joined.json()["my_role"]) == (201, "MEMBER")
    trip = host.get(f"/v1/trips/{trip_id}").json()
    assert [(m["nickname"], m["role"]) for m in trip["members"]] == [
        ("서윤", "HOST"),
        ("민준", "MEMBER"),
        ("지호", "MEMBER"),
        ("하은", "MEMBER"),
    ]
    assert [t["member_count"] for t in haeun.get("/v1/trips").json()["trips"]] == [4]

    # 2. 공유를 저장한다. 같은 링크를 다시 공유하면 기존 항목을 돌려준다(D22).
    insta = minjun.share(trip_id, url=INSTAGRAM)
    assert (insta.status_code, insta.json()["status"], insta.json()["duplicate"]) == (
        201,
        "RECEIVED",
        False,
    )
    insta_id = insta.json()["share_id"]
    again = jiho.share(trip_id, url=f"{INSTAGRAM}?igsh=abc123")
    assert (again.status_code, again.json()["share_id"], again.json()["duplicate"]) == (
        200,
        insta_id,
        True,
    )
    blog_id = jiho.share(trip_id, url=NAVER_BLOG).json()["share_id"]
    gukbap_id = haeun.share(trip_id, text="바모스국밥 해운대점").json()["share_id"]
    viewpoint_id = host.share(trip_id, text="바모스 전망대").json()["share_id"]
    listed = host.get(f"/v1/trips/{trip_id}/shares").json()["shares"]
    assert [s["share_id"] for s in listed] == [viewpoint_id, gukbap_id, blog_id, insta_id]
    assert host.get(f"/v1/trips/{trip_id}").json()["unresolved_count"] == 4

    # 3. 해석한다. 메타데이터를 얻지 못한 블로그 링크는 검색어를 고쳐 다시 검색한다.
    resolved = minjun.post(f"/v1/shares/{insta_id}/resolve").json()
    assert (resolved["status"], resolved["query"], _place_ids(resolved)) == (
        "NEEDS_CONFIRMATION",
        COFFEE_QUERY,
        [COFFEE],
    )
    assert resolved["clues"] == [{"name": "바모스커피", "branch": "해운대점", "region": None}]
    blog = jiho.post(f"/v1/shares/{blog_id}/resolve").json()
    assert (blog["status"], blog["fail_reason"], blog["suggestions"]) == (
        "NEEDS_INPUT",
        "METADATA_UNAVAILABLE",
        [],
    )
    blog = jiho.post(f"/v1/shares/{blog_id}/search", {"query": COFFEE_QUERY}).json()
    assert (blog["status"], blog["query"], _place_ids(blog)) == (
        "NEEDS_CONFIRMATION",
        COFFEE_QUERY,
        [COFFEE],
    )
    assert link_fetcher.calls == [INSTAGRAM, NAVER_BLOG]
    gukbap = haeun.post(f"/v1/shares/{gukbap_id}/resolve").json()
    assert (gukbap["status"], gukbap["query"], _place_ids(gukbap)) == (
        "NEEDS_CONFIRMATION",
        "바모스국밥 해운대점",
        [GUKBAP],
    )
    viewpoint = host.post(f"/v1/shares/{viewpoint_id}/resolve").json()
    assert (viewpoint["status"], _place_ids(viewpoint)) == ("NEEDS_CONFIRMATION", [VIEWPOINT])

    # 4. 장소를 확정한다. 같은 장소를 두 사람이 확정하면 후보 하나에 출처 둘이다(TC-03).
    confirmed = minjun.confirm_place(insta_id, COFFEE, COFFEE_QUERY, reason="바다 보이는 루프탑")
    assert confirmed.status_code == 201
    coffee_id = confirmed.json()["candidate_id"]
    assert confirmed.json() == {"candidate_id": coffee_id, "merged": False, "source_count": 1}
    merged = jiho.confirm_place(blog_id, COFFEE, COFFEE_QUERY, categories=["FOOD"])
    assert (merged.status_code, merged.json()) == (
        200,
        {"candidate_id": coffee_id, "merged": True, "source_count": 2},
    )
    gukbap_confirmed = haeun.confirm_place(gukbap_id, GUKBAP, gukbap["query"])
    assert gukbap_confirmed.status_code == 201
    gukbap_cid = gukbap_confirmed.json()["candidate_id"]
    viewpoint_confirmed = host.confirm_place(
        viewpoint_id, VIEWPOINT, viewpoint["query"], categories=["SIGHT", "CULTURE"]
    )
    assert viewpoint_confirmed.status_code == 201
    viewpoint_cid = viewpoint_confirmed.json()["candidate_id"]

    coffee = host.get(f"/v1/candidates/{coffee_id}").json()
    assert (coffee["categories"], coffee["reason"], coffee["added_by"]["nickname"]) == (
        ["CAFE"],
        "바다 보이는 루프탑",
        "민준",
    )
    assert [(s["share_id"], s["shared_by"]["nickname"]) for s in coffee["sources"]] == [
        (insta_id, "민준"),
        (blog_id, "지호"),
    ]
    assert coffee["source_count"] == 2
    assert _error_code(minjun.post(f"/v1/shares/{insta_id}/resolve")) == (409, "INVALID_STATE")
    duplicate = haeun.share(trip_id, url=INSTAGRAM).json()
    assert (duplicate["duplicate"], duplicate["status"], duplicate["candidate_id"]) == (
        True,
        "CONFIRMED",
        coffee_id,
    )
    candidates = host.get(f"/v1/trips/{trip_id}/candidates?sort=created").json()["candidates"]
    assert [(c["candidate_id"], c["categories"]) for c in candidates] == [
        (coffee_id, ["CAFE"]),
        (gukbap_cid, ["FOOD"]),
        (viewpoint_cid, ["SIGHT", "CULTURE"]),
    ]
    trip = host.get(f"/v1/trips/{trip_id}").json()
    assert (trip["candidate_count"], trip["confirmed_count"], trip["unresolved_count"]) == (3, 0, 0)

    # 5. 의사를 표시하고 바꾼다. 다시 보내면 이전 의사를 덮어쓴다.
    assert host.vote(coffee_id, "WANT").status_code == 200
    assert minjun.vote(coffee_id, "WANT").status_code == 200
    changed = jiho.vote(coffee_id, "HARD", hard_reason="BUDGET", memo="너무 비싸요")
    assert changed.json()["votes"] == {
        "want": 2,
        "neutral": 0,
        "hard": 1,
        "voted": 3,
        "not_voted": 1,
    }
    changed = jiho.vote(coffee_id, "NEUTRAL")
    assert (changed.status_code, changed.json()["memo"], changed.json()["votes"]) == (
        200,
        None,
        {"want": 2, "neutral": 1, "hard": 0, "voted": 3, "not_voted": 1},
    )
    assert _error_code(haeun.vote(gukbap_cid, "HARD")) == (422, "HARD_REASON_REQUIRED")
    for member in (host, minjun, jiho):
        assert member.vote(gukbap_cid, "WANT").status_code == 200
    assert (
        haeun.vote(gukbap_cid, "HARD", hard_reason="DIET", memo="국물을 못 먹어요").status_code
        == 200
    )
    assert minjun.vote(viewpoint_cid, "NEUTRAL").status_code == 200

    detail = host.get(f"/v1/candidates/{gukbap_cid}").json()
    assert (detail["my_vote"]["choice"], detail["hard_reasons"], detail["hard_memos"]) == (
        "WANT",
        [{"reason": "DIET", "count": 1}],
        [{"reason": "DIET", "memo": "국물을 못 먹어요"}],
    )
    assert host.get(f"/v1/candidates/{coffee_id}").json()["hard_reasons"] == []

    # 6. 집계 결과를 본다(설계서 10.3, api.md 9장).
    results = haeun.get(f"/v1/trips/{trip_id}/results").json()
    assert results["member_count"] == 4
    assert _result_rows(results, "agreeable") == [(coffee_id, "ACTIVE", 2, 1, 0, 1, [])]
    assert _result_rows(results, "needs_discussion") == [
        (gukbap_cid, "ACTIVE", 3, 0, 1, 0, [{"reason": "DIET", "count": 1}])
    ]
    assert _result_rows(results, "low_interest") == [(viewpoint_cid, "ACTIVE", 0, 1, 0, 3, [])]

    # 7. 방장만 확정한다. 확정된 후보는 의사를 바꿀 수 없다.
    assert _error_code(minjun.post(f"/v1/candidates/{coffee_id}/confirm")) == (403, "HOST_ONLY")
    decided = host.post(f"/v1/candidates/{coffee_id}/confirm")
    assert (decided.status_code, decided.json()["status"]) == (200, "CONFIRMED")
    assert decided.json()["confirmed_at"] is not None
    assert host.post(f"/v1/candidates/{gukbap_cid}/confirm").json()["status"] == "CONFIRMED"
    assert _error_code(haeun.vote(coffee_id, "WANT")) == (409, "CANDIDATE_LOCKED")
    assert host.get(f"/v1/candidates/{coffee_id}").json()["votes"]["not_voted"] == 1

    decisions = jiho.get(f"/v1/trips/{trip_id}/decisions").json()["groups"]
    assert [
        (group["category"], [c["candidate_id"] for c in group["candidates"]]) for group in decisions
    ] == [("FOOD", [gukbap_cid]), ("CAFE", [coffee_id])]
    assert decisions[1]["candidates"][0]["sources"] == [
        {"source_type": "INSTAGRAM", "source_url": INSTAGRAM},
        {"source_type": "NAVER_BLOG", "source_url": NAVER_BLOG},
    ]
    results = host.get(f"/v1/trips/{trip_id}/results").json()
    assert [item["status"] for item in results["agreeable"] + results["needs_discussion"]] == [
        "CONFIRMED",
        "CONFIRMED",
    ]

    # 8. 확정을 취소하면 다시 의사를 바꿀 수 있고 확정 목록에서 빠진다.
    assert _error_code(minjun.delete(f"/v1/candidates/{gukbap_cid}/confirm")) == (
        403,
        "HOST_ONLY",
    )
    undone = host.delete(f"/v1/candidates/{gukbap_cid}/confirm")
    assert (undone.status_code, undone.json()["status"], undone.json()["confirmed_at"]) == (
        200,
        "ACTIVE",
        None,
    )
    assert haeun.vote(gukbap_cid, "WANT").status_code == 200
    decisions = host.get(f"/v1/trips/{trip_id}/decisions").json()["groups"]
    assert [(g["category"], len(g["candidates"])) for g in decisions] == [("CAFE", 1)]
    results = host.get(f"/v1/trips/{trip_id}/results").json()
    assert [item["candidate_id"] for item in results["agreeable"]] == [gukbap_cid, coffee_id]
    assert results["needs_discussion"] == []
    trip = host.get(f"/v1/trips/{trip_id}").json()
    assert (trip["candidate_count"], trip["confirmed_count"]) == (3, 1)
