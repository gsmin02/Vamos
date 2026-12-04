from vamos.adapters.fake_place_search import FAKE_PLACES, FakePlaceSearchProvider
from vamos.adapters.place_search import PlaceSearchProvider, PlaceSuggestion, Rect, SearchRegion

BUSAN_RECT = Rect(min_lng=128.75, min_lat=34.88, max_lng=129.35, max_lat=35.40)
BUSAN = SearchRegion(name="부산", rect=BUSAN_RECT)
BUSAN_BY_NAME = SearchRegion(name="부산")


def _place(place_id: str, name: str, address: str, lat: float, lng: float) -> PlaceSuggestion:
    return PlaceSuggestion(
        provider_place_id=place_id,
        name=name,
        address=address,
        road_address=None,
        lat=lat,
        lng=lng,
        category_group_code="CE7",
        place_url=None,
    )


HAEUNDAE_CAFE = _place("1", "바모스커피 해운대점", "부산 해운대구 우동 1", 35.16, 129.16)
SEOMYEON_CAFE = _place("2", "바모스커피 서면점", "부산 부산진구 부전동 2", 35.157, 129.059)
HAEUNDAE_GUKBAP = _place("3", "바모스국밥 해운대점", "부산 해운대구 중동 3", 35.163, 129.163)
JEJU_CAFE = _place("4", "바모스커피 제주점", "제주특별자치도 제주시 일도이동 4", 33.5, 126.53)


def test_fake_finds_places_containing_every_query_word_in_list_order() -> None:
    provider: PlaceSearchProvider = FakePlaceSearchProvider(
        [HAEUNDAE_CAFE, HAEUNDAE_GUKBAP, SEOMYEON_CAFE]
    )

    assert provider.search("바모스커피", BUSAN) == [HAEUNDAE_CAFE, SEOMYEON_CAFE]
    assert provider.search("바모스커피 해운대", BUSAN) == [HAEUNDAE_CAFE]
    assert provider.search("해운대구 국밥", BUSAN) == [HAEUNDAE_GUKBAP]


def test_fake_keeps_only_places_inside_region_rect() -> None:
    provider = FakePlaceSearchProvider([JEJU_CAFE, HAEUNDAE_CAFE])

    assert provider.search("바모스커피", BUSAN) == [HAEUNDAE_CAFE]


def test_fake_matches_region_name_when_region_has_no_rect() -> None:
    provider = FakePlaceSearchProvider([JEJU_CAFE, SEOMYEON_CAFE])

    assert provider.search("바모스커피", BUSAN_BY_NAME) == [SEOMYEON_CAFE]


def test_fake_returns_at_most_five_places() -> None:
    places = [
        _place(str(number), f"바모스커피 {number}호점", "부산 해운대구 우동", 35.16, 129.16)
        for number in range(1, 7)
    ]
    provider = FakePlaceSearchProvider(places)

    assert provider.search("바모스커피", BUSAN) == places[:5]


def test_fake_returns_empty_list_without_match() -> None:
    provider = FakePlaceSearchProvider([HAEUNDAE_CAFE])

    assert provider.search("없는 가게", BUSAN) == []


def test_default_fake_finds_sample_place_in_busan() -> None:
    results = FakePlaceSearchProvider().search("바모스커피 해운대점", BUSAN)

    assert [place.name for place in results] == ["바모스커피 해운대점"]


def test_default_fake_places_have_unique_ids() -> None:
    place_ids = [place.provider_place_id for place in FAKE_PLACES]

    assert len(place_ids) == len(set(place_ids))
