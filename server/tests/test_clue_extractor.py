import pytest

from vamos.resolver.clue_extractor import Clue, MapShare, extract_clues, extract_map_share


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            "[카카오맵] 파도 커피\n부산 해운대구 파도로 12-3 2층\nhttps://kko.to/example",
            MapShare("파도 커피", "부산 해운대구 파도로 12-3 2층"),
            id="kakao-road-address",
        ),
        pytest.param(
            "[네이버 지도]\r\n파도 커피\r\n\r\n부산 해운대구 우동 12-3\r\n"
            "https://naver.me/example\r\n",
            MapShare("파도 커피", "부산 해운대구 우동 12-3"),
            id="naver-lot-address",
        ),
        pytest.param(
            "[카카오맵] 광화문역\n서울특별시 종로구 세종대로 지하172\nhttps://kko.to/example",
            MapShare("광화문역", "서울특별시 종로구 세종대로 지하172"),
            id="kakao-underground-road-address",
        ),
        pytest.param(
            "[네이버 지도]\n광화문역\n서울특별시 종로구 세종대로 지하 172\nhttps://naver.me/example",
            MapShare("광화문역", "서울특별시 종로구 세종대로 지하 172"),
            id="naver-underground-road-address",
        ),
        pytest.param(
            "파도 커피\n주소: 부산 해운대구 파도로 12\nhttps://map.naver.com/p/entry/place/123456",
            MapShare("파도 커피", "부산 해운대구 파도로 12"),
            id="labeled-address",
        ),
        pytest.param(
            "파도 커피 해운대점\nhttps://place.map.kakao.com/123456",
            MapShare("파도 커피 해운대점"),
            id="place-link-without-address",
        ),
    ],
)
def test_map_share_extracts_place_name_and_address(text: str, expected: MapShare) -> None:
    assert extract_map_share(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "https://naver.me/example",
        "[카카오맵]\nhttps://kko.to/example",
        "부산 해운대구 파도로 12\nhttps://kko.to/example",
        "주소:\nhttps://kko.to/example",
        "파도 커피\n부산 해운대구 파도로 12\nhttps://example.com/place",
        "파도 커피\n친구에게 보낸 설명\nhttps://naver.me/example",
    ],
)
def test_map_share_requires_a_place_name_and_map_link(text: str) -> None:
    assert extract_map_share(text) is None


def test_pin_phrase_gives_name_and_branch() -> None:
    # TC-02
    assert extract_clues(["📍○○커피 해운대점"]) == [Clue(name="○○커피", branch="해운대점")]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("📍 ○○커피 해운대점", Clue("○○커피", "해운대점"), id="space-after-pin"),
        pytest.param(
            "오늘의 카페 📍○○커피 해운대점 다녀옴", Clue("○○커피", "해운대점"), id="mid-line"
        ),
        pytest.param("📍○○커피", Clue("○○커피"), id="name-only"),
        pytest.param("📍○○커피 해운대점 (○○로 00)", Clue("○○커피", "해운대점"), id="parenthesis"),
        pytest.param("📍○○커피 해운대점 | 오션뷰", Clue("○○커피", "해운대점"), id="bar"),
        pytest.param("📍○○커피 해운대점 ☕️ 최고", Clue("○○커피", "해운대점"), id="emoji"),
        pytest.param("📍○○커피 해운대점 2층", Clue("○○커피", "해운대점"), id="after-branch"),
        pytest.param("📍상호: ○○커피 해운대점", Clue("○○커피", "해운대점"), id="name-label"),
        pytest.param("📍 매장명 : ○○커피", Clue("○○커피"), id="spaced-label"),
        pytest.param(
            "📍️파도 커피 해운대점", Clue("파도 커피", "해운대점"), id="pin-variation-selector"
        ),
        pytest.param(
            "📍파도커피 부산 해운대구 우동 123",
            Clue("파도커피 부산 해운대구 우동 123", region="부산"),
            id="name-with-address",
        ),
    ],
)
def test_pin_phrase(text: str, expected: Clue) -> None:
    assert extract_clues([text]) == [expected]


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("📍영업시간: 10:00~22:00", id="hours"),
        pytest.param("📍주소: 부산 해운대구 ○○로 00", id="address"),
        pytest.param("📍부산 해운대구 우동 123", id="unlabeled-lot-address"),
        pytest.param("📍부산광역시 해운대구 해운대로 123-4 2층", id="unlabeled-road-address"),
        pytest.param("📍️서울특별시 종로구 세종대로 지하 172", id="unlabeled-underground-address"),
    ],
)
def test_pin_fields_other_than_name_are_not_clues(text: str) -> None:
    assert extract_clues([text]) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param('"○○커피" 다녀왔어요', Clue("○○커피"), id="double"),
        pytest.param("“○○커피” 다녀왔어요", Clue("○○커피"), id="curly-double"),
        pytest.param("‘○○커피’ 다녀왔어요", Clue("○○커피"), id="curly-single"),
        pytest.param("'○○커피'에서 마신 라떼", Clue("○○커피"), id="single-with-particle"),
        pytest.param("「○○커피」 후기", Clue("○○커피"), id="corner-brackets"),
        pytest.param("『○○커피』 후기", Clue("○○커피"), id="white-corner-brackets"),
        pytest.param("“○○커피(해운대)” 후기", Clue("○○커피"), id="parenthesis-in-quotes"),
        pytest.param("“파도·커피”", Clue("파도·커피"), id="punctuation-in-quotes"),
        pytest.param(
            "📍“파도·커피” 해운대점", Clue("파도·커피", "해운대점"), id="pinned-quoted-name"
        ),
        pytest.param("“○○커피 해운대점” 후기", Clue("○○커피", "해운대점"), id="branch-in-quotes"),
    ],
)
def test_quoted_name(text: str, expected: Clue) -> None:
    assert extract_clues([text]) == [expected]


def test_apostrophe_is_not_a_quote() -> None:
    assert extract_clues(["Mom's Touch랑 Tom's Burger 비교"]) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("○○커피 해운대점 다녀왔어요", Clue("○○커피", "해운대점"), id="name-branch"),
        pytest.param(
            "어제 ○○커피 해운대점에서 브런치", Clue("○○커피", "해운대점"), id="with-particle"
        ),
        pytest.param("△△식당 2호점 오픈", Clue("△△식당", "2호점"), id="numbered"),
        pytest.param("○○커피 본점은 웨이팅이 길다", Clue("○○커피", "본점"), id="main-branch"),
        pytest.param("'○○커피' 해운대점 추천", Clue("○○커피", "해운대점"), id="quoted-name"),
        pytest.param(
            "“파도 커피” 해운대점", Clue("파도 커피", "해운대점"), id="quoted-multiword-name"
        ),
        pytest.param(
            "어제“파도 커피” 해운대점에서", Clue("파도 커피", "해운대점"), id="quote-after-word"
        ),
        pytest.param(
            "어제'파도 커피' 해운대점", Clue("파도 커피", "해운대점"), id="single-quote-after-word"
        ),
    ],
)
def test_name_followed_by_branch(text: str, expected: Clue) -> None:
    assert extract_clues([text]) == [expected]


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("맛 평점 4.5점 만점에 5점", id="scores"),
        pytest.param("가격 장점 단점 정리", id="merits"),
        pytest.param("근처 편의점 음식점 많음", id="store-types"),
    ],
)
def test_words_ending_with_jeom_are_not_always_branches(text: str) -> None:
    assert extract_clues([text]) == []


def test_hashtag_names_skip_generic_tags() -> None:
    text = "#바다커피 #먹스타그램 #카페투어 #해운대맛집 #ootd"

    assert extract_clues([text]) == [Clue("바다커피")]


def test_hashtag_name_may_start_with_region_name() -> None:
    assert extract_clues(["#부산시민공원 #부산카페"]) == [Clue("부산시민공원", region="부산")]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("부산 파도커피", [Clue("파도커피", region="부산")], id="shop-name"),
        pytest.param("부산 카페", [], id="category-only"),
        pytest.param(
            "부산에서 파도커피를 찾았다", [Clue("파도커피", region="부산")], id="with-particles"
        ),
        pytest.param("어제 파도커피 다녀옴", [], id="without-region"),
        pytest.param("부산 바다 구경", [], id="common-noun"),
        pytest.param("부산 오션뷰호텔 추천", [], id="category-before-shop-type"),
    ],
)
def test_shop_name_next_to_region_name(text: str, expected: list[Clue]) -> None:
    assert extract_clues([text]) == expected


def test_shop_name_next_to_region_name_comes_after_hashtags() -> None:
    assert extract_clues(["부산 노을횟집 #바다커피"]) == [
        Clue("바다커피", region="부산"),
        Clue("노을횟집", region="부산"),
    ]


@pytest.mark.parametrize(
    ("text", "region"),
    [
        pytest.param("부산 여행 📍○○커피 해운대점", "부산", id="province"),
        pytest.param("부산광역시 해운대구 📍○○커피 해운대점", "부산", id="official-name"),
        pytest.param("경상남도 통영 📍○○커피 해운대점", "경남", id="official-name-alias"),
        pytest.param("제주도에서 📍○○커피 해운대점", "제주", id="with-particle"),
        pytest.param("📍○○커피 해운대점 #부산카페", "부산", id="hashtag"),
        pytest.param("#강릉카페 📍○○커피 해운대점", "강릉", id="city"),
        pytest.param("대구탕 한 그릇 📍○○커피 해운대점", None, id="word-starting-with-region"),
    ],
)
def test_region_name_fills_region(text: str, region: str | None) -> None:
    assert extract_clues([text]) == [Clue("○○커피", "해운대점", region)]


def test_first_region_name_across_texts_wins() -> None:
    texts = ["📍○○커피 해운대점", "서울 카페 투어", "부산 바다"]

    assert extract_clues(texts) == [Clue("○○커피", "해운대점", "서울")]


def test_clues_follow_rule_priority_across_texts() -> None:
    texts = ["#바다커피 “파도식당”", "△△베이커리 본점 빵", "📍○○커피 해운대점"]

    assert extract_clues(texts) == [
        Clue("○○커피", "해운대점"),
        Clue("△△베이커리", "본점"),
        Clue("파도식당"),
        Clue("바다커피"),
    ]


def test_same_clue_appears_once() -> None:
    texts = ["📍○○커피 해운대점", "“○○커피 해운대점”", "○○커피 해운대점 후기"]

    assert extract_clues(texts) == [Clue("○○커피", "해운대점")]


@pytest.mark.parametrize(
    "text", ["📍파도 커피 해운대점에서", "“파도 커피 해운대점”", "📍 상호: 파도 커피 해운대점"]
)
def test_marked_multiword_name_stays_whole(text: str) -> None:
    assert extract_clues([text]) == [Clue("파도 커피", "해운대점")]


def test_name_without_branch_is_dropped_after_same_name() -> None:
    assert extract_clues(["📍바다커피 해운대점 #바다커피"]) == [Clue("바다커피", "해운대점")]


def test_other_branches_of_same_name_are_kept() -> None:
    assert extract_clues(["📍바다커피 해운대점 📍바다커피 광안리점"]) == [
        Clue("바다커피", "해운대점"),
        Clue("바다커피", "광안리점"),
    ]


@pytest.mark.parametrize("reverse", [False, True])
def test_single_branch_enriches_first_clue_before_limit(reverse: bool) -> None:
    texts = ["📍파도커피 📍등대커피 📍바다커피 📍하늘커피 📍달커피", "파도커피 해운대점"]

    assert extract_clues(reversed(texts) if reverse else texts) == [
        Clue("파도커피", "해운대점"),
        Clue("등대커피"),
        Clue("바다커피"),
        Clue("하늘커피"),
        Clue("달커피"),
    ]


def test_multiple_branches_keep_their_own_priority() -> None:
    texts = ["📍파도커피 📍등대커피", "파도커피 해운대점", "파도커피 광안리점"]

    assert extract_clues(texts) == [
        Clue("등대커피"),
        Clue("파도커피", "해운대점"),
        Clue("파도커피", "광안리점"),
    ]


def test_keeps_first_five_clues() -> None:
    text = "#바다커피 #파도식당 #모래베이커리 #노을횟집 #등대분식 #갈매기국밥"

    assert extract_clues([text]) == [
        Clue("바다커피"),
        Clue("파도식당"),
        Clue("모래베이커리"),
        Clue("노을횟집"),
        Clue("등대분식"),
    ]


@pytest.mark.parametrize(
    "texts",
    [
        pytest.param([], id="no-input"),
        pytest.param(["", "  \n\t"], id="blank"),
        pytest.param(["오늘도 즐거웠어요"], id="plain-text"),
        pytest.param(["서울 여행 #부산 #맛집"], id="region-and-generic-tags"),
        pytest.param(["📍맛집 “부산” '***'"], id="markers-without-place-names"),
        pytest.param(["📍 https://example.com/서울#바다커피"], id="url-with-fragment"),
    ],
)
def test_no_clues_returns_empty_list(texts: list[str]) -> None:
    assert extract_clues(texts) == []


def test_url_path_does_not_fill_region() -> None:
    assert extract_clues(["https://example.com/서울 📍파도 커피"]) == [Clue("파도 커피")]
