"""키 없이 쓰는 장소 검색(R-04). PLACE_SEARCH_PROVIDER=fake(기본값)일 때 쓴다(D11).

고정된 장소 목록에서 찾으므로 같은 입력에는 늘 같은 결과를 낸다. 목록의 장소와 주소는 모두
지어낸 것이다.
"""

from collections.abc import Sequence

from vamos.adapters.place_search import MAX_RESULTS, PlaceSuggestion, Rect, SearchRegion


def _place(
    number: int,
    name: str,
    address: str,
    road_address: str | None,
    lat: float,
    lng: float,
    category_group_code: str | None,
) -> PlaceSuggestion:
    return PlaceSuggestion(
        provider_place_id=f"fake-{number}",
        name=name,
        address=address,
        road_address=road_address,
        lat=lat,
        lng=lng,
        category_group_code=category_group_code,
        place_url=None,
    )


# 범주 추천(설계서 13.3)의 그룹 코드를 모두 담고, 범주가 없는 코드(PK6)와 코드 없는 장소도 둔다.
FAKE_PLACES: tuple[PlaceSuggestion, ...] = (
    _place(
        1,
        "바모스커피 해운대점",
        "부산 해운대구 바모스동 1-1",
        "부산 해운대구 바모스로 11",
        35.1587,
        129.1604,
        "CE7",
    ),
    _place(
        2,
        "바모스국밥 해운대점",
        "부산 해운대구 바모스동 2-1",
        "부산 해운대구 바모스로 22",
        35.1630,
        129.1635,
        "FD6",
    ),
    _place(
        3,
        "바모스 전망대",
        "부산 해운대구 바모스동 3-1",
        "부산 해운대구 바모스로 33",
        35.1550,
        129.1520,
        "AT4",
    ),
    _place(
        4,
        "바모스 미술관",
        "부산 수영구 바모스동 4-1",
        "부산 수영구 바모스로 44",
        35.1530,
        129.1180,
        "CT1",
    ),
    _place(
        5,
        "바모스마트 해운대점",
        "부산 해운대구 바모스동 5-1",
        "부산 해운대구 바모스로 55",
        35.1690,
        129.1700,
        "MT1",
    ),
    _place(
        6,
        "바모스호텔 해운대",
        "부산 해운대구 바모스동 6-1",
        "부산 해운대구 바모스로 66",
        35.1600,
        129.1650,
        "AD5",
    ),
    _place(
        7,
        "바모스 공영주차장",
        "부산 해운대구 바모스동 7-1",
        None,
        35.1610,
        129.1590,
        "PK6",
    ),
    _place(
        8,
        "바모스 포장마차",
        "부산 해운대구 바모스동 8-1",
        None,
        35.1585,
        129.1610,
        None,
    ),
    _place(
        9,
        "바모스커피 제주점",
        "제주특별자치도 제주시 바모스동 9-1",
        "제주특별자치도 제주시 바모스로 99",
        33.4996,
        126.5312,
        "CE7",
    ),
    _place(
        10,
        "바모스커피 강남점",
        "서울 강남구 바모스동 10-1",
        "서울 강남구 바모스로 100",
        37.4979,
        127.0276,
        "CE7",
    ),
)


class FakePlaceSearchProvider:
    """고정 목록에서 검색어의 낱말을 모두 포함하는 장소를 목록 순서대로 찾는다.

    낱말은 장소명과 두 주소에서 찾는다. 사각 범위가 있는 지역은 좌표로 거르고, 이름만 있는
    지역은 Kakao 구현처럼 지역 이름의 낱말도 포함해야 한다.
    """

    allows_place_persistence: bool = True

    def __init__(self, places: Sequence[PlaceSuggestion] = FAKE_PLACES) -> None:
        self._places = tuple(places)

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        words = query.casefold().split()
        if region.rect is None:
            words += region.name.casefold().split()
        found = [
            place
            for place in self._places
            if _contains_all(place, words) and _in_rect(place, region.rect)
        ]
        return found[:MAX_RESULTS]


def _contains_all(place: PlaceSuggestion, words: list[str]) -> bool:
    text = " ".join(filter(None, (place.name, place.address, place.road_address))).casefold()
    return all(word in text for word in words)


def _in_rect(place: PlaceSuggestion, rect: Rect | None) -> bool:
    if rect is None:
        return True
    return rect.min_lng <= place.lng <= rect.max_lng and rect.min_lat <= place.lat <= rect.max_lat
