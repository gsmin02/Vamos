import pytest

from vamos.resolver.source_parser import detect_source_type, find_first_url, normalize_url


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


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        pytest.param(
            "https://www.instagram.com/p/C1a2B3c4D5e/",
            "INSTAGRAM",
            id="instagram-post",
        ),
        pytest.param(
            "https://www.instagram.com/reel/C1a2B3c4D5e/?igsh=MWZ0bGZ",
            "INSTAGRAM",
            id="instagram-reel",
        ),
        pytest.param(
            "https://instagram.com/p/C1a2B3c4D5e/",
            "INSTAGRAM",
            id="instagram-without-www",
        ),
        pytest.param(
            "https://blog.naver.com/haeundae_cafe/223456789012",
            "NAVER_BLOG",
            id="naver-blog-pc",
        ),
        pytest.param(
            "https://m.blog.naver.com/haeundae_cafe/223456789012",
            "NAVER_BLOG",
            id="naver-blog-mobile",
        ),
        pytest.param(
            "https://blog.naver.com/PostView.naver?blogId=haeundae_cafe&logNo=223456789012",
            "NAVER_BLOG",
            id="naver-blog-pc-postview",
        ),
        pytest.param("https://naver.me/5AbCdEfG", "NAVER_MAP", id="naver-map-short-link"),
        pytest.param(
            "https://map.naver.com/p/entry/place/1234567890",
            "NAVER_MAP",
            id="naver-map-pc",
        ),
        pytest.param(
            "https://m.place.naver.com/restaurant/1234567890/home",
            "NAVER_MAP",
            id="naver-map-place-page",
        ),
        pytest.param("https://kko.to/AbCdEf12", "KAKAO_MAP", id="kakao-map-short-link"),
        pytest.param(
            "https://place.map.kakao.com/12345678",
            "KAKAO_MAP",
            id="kakao-map-place-page",
        ),
        pytest.param(
            "https://map.kakao.com/link/map/12345678",
            "KAKAO_MAP",
            id="kakao-map-pc",
        ),
        pytest.param("https://example.com/cafe", "OTHER", id="other-web"),
        pytest.param("https://www.naver.com/", "OTHER", id="naver-portal"),
        pytest.param("https://cafe.naver.com/busantrip/123", "OTHER", id="naver-cafe"),
        pytest.param("https://www.kakao.com/", "OTHER", id="kakao-portal"),
    ],
)
def test_detect_source_type_by_link_table(url: str, expected: str) -> None:
    assert detect_source_type(url) == expected


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        pytest.param(
            "HTTPS://WWW.INSTAGRAM.COM/p/C1a2B3c4D5e/",
            "INSTAGRAM",
            id="uppercase-host",
        ),
        pytest.param(
            "https://www.instagram.com:443/p/C1a2B3c4D5e/",
            "INSTAGRAM",
            id="explicit-port",
        ),
        pytest.param(
            "https://notinstagram.com/p/C1a2B3c4D5e/",
            "OTHER",
            id="lookalike-suffix",
        ),
        pytest.param(
            "https://instagram.com.example.net/p/C1a2B3c4D5e/",
            "OTHER",
            id="lookalike-prefix",
        ),
        pytest.param(
            "https://instagram.com@example.net/p/C1a2B3c4D5e/",
            "OTHER",
            id="userinfo-trick",
        ),
        pytest.param(
            "https://example.com/blog.naver.com/haeundae_cafe/223456789012",
            "OTHER",
            id="host-in-path",
        ),
        pytest.param(
            "https://example.com/?u=https://www.instagram.com/p/C1a2B3c4D5e/",
            "OTHER",
            id="link-in-query",
        ),
    ],
)
def test_detect_source_type_matches_host_not_text(url: str, expected: str) -> None:
    assert detect_source_type(url) == expected


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        pytest.param(
            "https://www.instagram.com/p/C1a2B3c4D5e/?igsh=MWZ0bGZ",
            "https://www.instagram.com/p/C1a2B3c4D5e/",
            id="igsh",
        ),
        pytest.param(
            "https://www.instagram.com/reel/C1a2B3c4D5e/?igshid=YmMyMTA2M2Y=",
            "https://www.instagram.com/reel/C1a2B3c4D5e/",
            id="igshid",
        ),
        pytest.param(
            "https://m.blog.naver.com/haeundae_cafe/223456789012?utm_source=kakao&utm_medium=share",
            "https://m.blog.naver.com/haeundae_cafe/223456789012",
            id="utm-prefix",
        ),
        pytest.param(
            "https://example.com/cafe?fbclid=IwAR0abc&gclid=Cj0KCQ",
            "https://example.com/cafe",
            id="click-ids",
        ),
        pytest.param(
            "https://blog.naver.com/PostView.naver?blogId=haeundae_cafe&utm_source=kakao&logNo=223456789012",
            "https://blog.naver.com/PostView.naver?blogId=haeundae_cafe&logNo=223456789012",
            id="keeps-other-params-in-order",
        ),
        pytest.param(
            "https://example.com/search?q=%EB%B6%80%EC%82%B0%20%EC%B9%B4%ED%8E%98&utm_campaign=x",
            "https://example.com/search?q=%EB%B6%80%EC%82%B0%20%EC%B9%B4%ED%8E%98",
            id="keeps-param-encoding",
        ),
        pytest.param(
            "HTTPS://WWW.Instagram.COM/p/C1a2B3c4D5e/",
            "https://www.instagram.com/p/C1a2B3c4D5e/",
            id="lowercases-scheme-and-host-only",
        ),
        pytest.param(
            "https://example.com:443/cafe",
            "https://example.com/cafe",
            id="default-https-port",
        ),
        pytest.param(
            "http://example.com:80/cafe",
            "http://example.com/cafe",
            id="default-http-port",
        ),
        pytest.param(
            "https://example.com:8443/cafe",
            "https://example.com:8443/cafe",
            id="keeps-other-port",
        ),
        pytest.param("https://example.com", "https://example.com/", id="empty-path"),
        pytest.param(
            "https://example.com?utm_source=kakao",
            "https://example.com/",
            id="empty-path-and-query",
        ),
        pytest.param(
            "https://place.map.kakao.com/12345678#comment",
            "https://place.map.kakao.com/12345678#comment",
            id="keeps-fragment",
        ),
        pytest.param(
            "https://example.com/cafe?utm_source=kakao#menu",
            "https://example.com/cafe#menu",
            id="fragment-after-removed-query",
        ),
        pytest.param(
            "https://naver.me/5AbCdEfG",
            "https://naver.me/5AbCdEfG",
            id="already-normalized",
        ),
    ],
)
def test_normalize_url(url: str, expected: str) -> None:
    assert normalize_url(url) == expected


@pytest.mark.parametrize(
    ("first", "second"),
    [
        pytest.param(
            "https://www.instagram.com/p/C1a2B3c4D5e/?igsh=MWZ0bGZ",
            "https://www.instagram.com/p/C1a2B3c4D5e/?igsh=ZGQ5ZjM4",
            id="same-post-other-sharer",
        ),
        pytest.param(
            "https://www.instagram.com/p/C1a2B3c4D5e/?utm_source=ig_web_copy_link",
            "https://www.instagram.com/p/C1a2B3c4D5e/",
            id="web-copy-link",
        ),
        pytest.param(
            "https://Blog.Naver.com:443/haeundae_cafe/223456789012",
            "https://blog.naver.com/haeundae_cafe/223456789012",
            id="host-case-and-port",
        ),
    ],
)
def test_normalize_url_treats_variants_as_same_link(first: str, second: str) -> None:
    assert normalize_url(first) == normalize_url(second)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        pytest.param(
            "https://www.instagram.com/p/C1a2B3c4D5e/",
            "https://www.instagram.com/p/c1a2b3c4d5e/",
            id="post-code-case",
        ),
        pytest.param(
            "https://naver.me/5AbCdEfG",
            "https://naver.me/5abcdefg",
            id="short-link-case",
        ),
        pytest.param(
            "https://blog.naver.com/PostView.naver?blogId=haeundae_cafe&logNo=223456789012",
            "https://blog.naver.com/PostView.naver?blogId=haeundae_cafe&logNo=223456789013",
            id="post-in-query",
        ),
    ],
)
def test_normalize_url_keeps_different_links_apart(first: str, second: str) -> None:
    assert normalize_url(first) != normalize_url(second)
