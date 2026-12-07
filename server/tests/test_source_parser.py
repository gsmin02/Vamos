import pytest

from vamos.resolver.source_parser import (
    InvalidUrlError,
    detect_source_type,
    find_first_url,
    normalize_url,
    validate_url,
)

LINK_PREFIX = "https://example.com/"


def _link_of_length(length: int, filler: str = "a") -> str:
    return LINK_PREFIX + filler * (length - len(LINK_PREFIX))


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
        pytest.param(
            "web+https://example.org/a https://example.org/b",
            "https://example.org/b",
            id="other-scheme-ending-in-https",
        ),
        pytest.param(
            "web+https://example.org/a (https://example.org/b)",
            "https://example.org/b",
            id="link-in-parens-after-other-scheme",
        ),
        pytest.param("여기https://naver.me/Abc123", "https://naver.me/Abc123", id="after-hangul"),
        pytest.param(
            "추천 1.https://naver.me/Abc123", "https://naver.me/Abc123", id="after-number"
        ),
    ],
)
def test_find_first_url_checks_scheme_boundary(text: str, expected: str) -> None:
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
        pytest.param(
            "https://www.instagram.com./p/C1a2B3c4D5e/",
            "INSTAGRAM",
            id="trailing-dot-subdomain",
        ),
        pytest.param("https://naver.me./5AbCdEfG", "NAVER_MAP", id="trailing-dot-host"),
        pytest.param(
            "https://www.instagram.com../p/C1a2B3c4D5e/",
            "OTHER",
            id="two-trailing-dots",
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
        pytest.param(
            "https://example.com:0443/cafe",
            "https://example.com/cafe",
            id="default-https-port-with-leading-zero",
        ),
        pytest.param(
            "http://example.com:080/cafe",
            "http://example.com/cafe",
            id="default-http-port-with-leading-zero",
        ),
        pytest.param(
            "https://[2001:DB8::1]:0443/cafe",
            "https://[2001:db8::1]/cafe",
            id="ipv6-default-port",
        ),
        pytest.param(
            "https://[2001:db8::1]:8443/cafe",
            "https://[2001:db8::1]:8443/cafe",
            id="ipv6-keeps-other-port",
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
            "https://example.org/cafe#",
            "https://example.org/cafe#",
            id="keeps-empty-fragment",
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
        pytest.param(
            "https://example.org/cafe#",
            "https://example.org/cafe",
            id="empty-fragment",
        ),
        pytest.param(
            "https://www.instagram.com./p/C1a2B3c4D5e/",
            "https://www.instagram.com/p/C1a2B3c4D5e/",
            id="trailing-dot-host",
        ),
    ],
)
def test_normalize_url_keeps_different_links_apart(first: str, second: str) -> None:
    assert normalize_url(first) != normalize_url(second)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        pytest.param(
            "https://www.instagram.com/p/C1a2B3c4D5e/",
            "https://www.instagram.com/p/C1a2B3c4D5e/",
            id="https",
        ),
        pytest.param("http://example.com", "http://example.com", id="http-without-path"),
        pytest.param(
            "  https://naver.me/5AbCdEfG\n",
            "https://naver.me/5AbCdEfG",
            id="strips-surrounding-whitespace",
        ),
        pytest.param(
            "https://namu.wiki/w/해운대",
            "https://namu.wiki/w/해운대",
            id="non-ascii-path",
        ),
        pytest.param(
            "https://[2001:db8::1]:8443/cafe",
            "https://[2001:db8::1]:8443/cafe",
            id="ipv6-host",
        ),
        pytest.param(
            "http://127.0.0.1:8000/cafe",
            "http://127.0.0.1:8000/cafe",
            id="ipv4-host",
        ),
        pytest.param("https://예시.한국/카페", "https://예시.한국/카페", id="non-ascii-host"),
        pytest.param(
            "https://example.com/@haeundae_cafe",
            "https://example.com/@haeundae_cafe",
            id="at-sign-in-path",
        ),
    ],
)
def test_validate_url_returns_link(url: str, expected: str) -> None:
    assert validate_url(url) == expected


@pytest.mark.parametrize(
    "url",
    [
        pytest.param("hello", id="not-a-link-tc11"),
        pytest.param("", id="empty"),
        pytest.param("   ", id="blank"),
        pytest.param("ftp://example.com/menu.pdf", id="ftp-scheme"),
        pytest.param("javascript:alert(1)", id="javascript-scheme"),
        pytest.param("www.instagram.com/p/C1a2B3c4D5e/", id="no-scheme"),
        pytest.param("//example.com/cafe", id="scheme-relative"),
        pytest.param("http://", id="no-host"),
        pytest.param("https:///cafe", id="empty-host"),
        pytest.param("https:example.com", id="no-slashes"),
        pytest.param("https://naver.me/5AbCdEfG 여기 맛집", id="whitespace-inside"),
        pytest.param("https://example.com/\x00cafe", id="control-character"),
        pytest.param("http://example.com:99999/cafe", id="port-out-of-range"),
        pytest.param("http://example.com:abc/cafe", id="port-not-number"),
        pytest.param("http://[::1/cafe", id="broken-ipv6-host"),
        pytest.param("https://cafe|menu.example/", id="pipe-in-host"),
        pytest.param("https://example.com\\.instagram.com/", id="backslash-in-host"),
        pytest.param("https://cafe^menu.example/", id="caret-in-host"),
        pytest.param("https://cafe%zzmenu.example/", id="broken-percent-in-host"),
        pytest.param("http://[v1.cafe]/", id="ipvfuture-host"),
        pytest.param("https://user:secret@example.com/cafe", id="userinfo-with-password"),
        pytest.param("https://user@example.com/cafe", id="userinfo-without-password"),
        pytest.param("https://@example.com/cafe", id="empty-userinfo"),
        pytest.param("https://example.com\\@evil.example/", id="backslash-userinfo"),
    ],
)
def test_validate_url_rejects_non_http_link(url: str) -> None:
    with pytest.raises(InvalidUrlError):
        validate_url(url)


@pytest.mark.parametrize("url", ["https://example.com:0/", "https://[::::]/"])
def test_rejects_invalid_port_or_ipv6_literal(url: str) -> None:
    with pytest.raises(InvalidUrlError):
        validate_url(url)


@pytest.mark.parametrize("host", ["example.com", "[2001:db8::1]"])
def test_removes_empty_port_delimiter(host: str) -> None:
    assert normalize_url(validate_url(f"https://{host}:/p/1")) == f"https://{host}/p/1"


@pytest.mark.parametrize(
    "filler",
    [pytest.param("a", id="ascii"), pytest.param("가", id="hangul-code-points")],
)
def test_validate_url_accepts_up_to_2048_characters(filler: str) -> None:
    link = _link_of_length(2048, filler)

    assert validate_url(link) == link


@pytest.mark.parametrize(
    "filler",
    [pytest.param("a", id="ascii"), pytest.param("가", id="hangul-code-points")],
)
def test_validate_url_rejects_over_2048_characters(filler: str) -> None:
    with pytest.raises(InvalidUrlError):
        validate_url(_link_of_length(2049, filler))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param(
            f"{_link_of_length(2049)} https://naver.me/5AbCdEfG",
            "https://naver.me/5AbCdEfG",
            id="skips-over-2048",
        ),
        pytest.param(
            f"{_link_of_length(2048)} https://naver.me/5AbCdEfG",
            _link_of_length(2048),
            id="keeps-2048",
        ),
        pytest.param(
            "https://... 그리고 https://naver.me/5AbCdEfG",
            "https://naver.me/5AbCdEfG",
            id="skips-host-less",
        ),
        pytest.param(
            "http://example.com:99999/cafe https://naver.me/5AbCdEfG",
            "https://naver.me/5AbCdEfG",
            id="skips-bad-port",
        ),
        pytest.param(
            "https://cafe|menu.example/ https://naver.me/5AbCdEfG",
            "https://naver.me/5AbCdEfG",
            id="skips-invalid-host",
        ),
        pytest.param(
            "https://user:secret@example.com/cafe https://naver.me/5AbCdEfG",
            "https://naver.me/5AbCdEfG",
            id="skips-userinfo",
        ),
        pytest.param(_link_of_length(2049), None, id="none-when-only-invalid"),
    ],
)
def test_find_first_url_skips_invalid_links(text: str, expected: str | None) -> None:
    assert find_first_url(text) == expected
