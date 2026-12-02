import pytest

from vamos.resolver.source_parser import find_first_url


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            "https://www.instagram.com/p/C1a2B3c4D5e/?igsh=MWZ0bGZ",
            "https://www.instagram.com/p/C1a2B3c4D5e/?igsh=MWZ0bGZ",
            id="link-only",
        ),
        pytest.param(
            "[카카오맵] ○○커피 해운대점\n부산 해운대구 ○○로 00\nhttps://kko.to/AbCdEf12",
            "https://kko.to/AbCdEf12",
            id="map-app-share-text",
        ),
        pytest.param(
            "여기 가 보자 http://example.com/cafe 진짜 맛집",
            "http://example.com/cafe",
            id="link-in-sentence",
        ),
        pytest.param(
            "https://naver.me/First1 https://naver.me/Second2",
            "https://naver.me/First1",
            id="first-of-two",
        ),
        pytest.param(
            "ftp://example.com/menu.pdf 그리고 https://naver.me/Abc123",
            "https://naver.me/Abc123",
            id="skips-other-scheme",
        ),
        pytest.param(
            "HTTPS://www.instagram.com/reel/C1a2B3c4D5e/",
            "HTTPS://www.instagram.com/reel/C1a2B3c4D5e/",
            id="scheme-case-insensitive",
        ),
        pytest.param(
            "블로그 https://namu.wiki/w/해운대 참고",
            "https://namu.wiki/w/해운대",
            id="non-ascii-path",
        ),
    ],
)
def test_find_first_url_returns_first_http_link(text: str, expected: str) -> None:
    assert find_first_url(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("여기 https://naver.me/Abc123.", "https://naver.me/Abc123", id="period"),
        pytest.param("https://naver.me/Abc123, 여기도", "https://naver.me/Abc123", id="comma"),
        pytest.param("https://naver.me/Abc123!!", "https://naver.me/Abc123", id="exclamations"),
        pytest.param(
            "여기 어때 https://naver.me/Abc123?", "https://naver.me/Abc123", id="question"
        ),
        pytest.param("'https://naver.me/Abc123'", "https://naver.me/Abc123", id="single-quotes"),
        pytest.param('"https://naver.me/Abc123"', "https://naver.me/Abc123", id="double-quotes"),
        pytest.param("<https://naver.me/Abc123>", "https://naver.me/Abc123", id="angle-brackets"),
        pytest.param(
            "링크(https://naver.me/Abc123) 확인", "https://naver.me/Abc123", id="in-parens"
        ),
        pytest.param("(https://naver.me/Abc123).", "https://naver.me/Abc123", id="parens-period"),
        pytest.param(
            "https://en.wikipedia.org/wiki/Busan_(city)",
            "https://en.wikipedia.org/wiki/Busan_(city)",
            id="balanced-parens-kept",
        ),
        pytest.param(
            "(https://en.wikipedia.org/wiki/Busan_(city))",
            "https://en.wikipedia.org/wiki/Busan_(city)",
            id="balanced-parens-in-parens",
        ),
        pytest.param(
            "https://map.naver.com/p/search/커피?c=15.00,0,0,0,dh",
            "https://map.naver.com/p/search/커피?c=15.00,0,0,0,dh",
            id="inner-punctuation-kept",
        ),
    ],
)
def test_find_first_url_drops_trailing_punctuation(text: str, expected: str) -> None:
    assert find_first_url(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("부산 해운대 ○○커피", id="place-name-only"),
        pytest.param("", id="empty"),
        pytest.param("www.instagram.com/p/C1a2B3c4D5e/", id="no-scheme"),
        pytest.param("ftp://example.com/menu.pdf", id="other-scheme"),
        pytest.param("https:// 띄어 쓴 주소", id="scheme-without-host"),
    ],
)
def test_find_first_url_returns_none_without_http_link(text: str) -> None:
    assert find_first_url(text) is None
