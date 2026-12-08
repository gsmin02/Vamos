"""링크 메타데이터 조회(R-02) 테스트.

실제 네트워크를 쓰지 않는다. FakeResolver(가짜 DNS 해석기)가 호스트 이름을 정해 둔 주소로
바꾸고, FakeNetwork(가짜 네트워크 백엔드)가 주소마다 정해 둔 HTTP 응답을 돌려준다.
"""

import socket
import ssl
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from http import HTTPStatus
from pathlib import Path
from threading import Barrier, BoundedSemaphore, Event
from typing import Any

import httpcore2
import pytest

from vamos.core.config import get_settings
from vamos.resolver import link_fetcher
from vamos.resolver.link_fetcher import (
    FetchFailure,
    LinkFetchError,
    LinkMetadata,
    SafeLinkFetcher,
    build_link_metadata_fetcher,
)

HOST = "example.com"
URL = f"https://{HOST}/post"
# 공인 주소. 문서용 대역(192.0.2.0/24 등)은 공인 주소가 아니라 쓰지 않는다.
PUBLIC_IP = "93.184.216.34"
OTHER_PUBLIC_IP = "8.8.8.8"
# '똠'은 EUC-KR 표에 없고 확장인 CP949에만 있다. 한국어 사이트의 EUC-KR은 실제로 CP949다.
KOREAN_TITLE = "해운대 똠양꿍 맛집"


def http_response(
    body: bytes = b"",
    *,
    status: int = 200,
    content_type: str | None = "text/html; charset=utf-8",
    headers: dict[str, str] | None = None,
) -> bytes:
    """HTTP/1.1 응답 바이트를 만든다."""
    fields = {"Content-Length": str(len(body))}
    if content_type is not None:
        fields["Content-Type"] = content_type
    fields.update(headers or {})
    head = f"HTTP/1.1 {status} {HTTPStatus(status).phrase}\r\n"
    head += "".join(f"{name}: {value}\r\n" for name, value in fields.items())
    return (head + "\r\n").encode("latin-1") + body


def html_page(head: str, body: str = "") -> bytes:
    return f"<!DOCTYPE html><html><head>{head}</head><body>{body}</body></html>".encode()


class FakeStream(httpcore2.NetworkStream):
    """정해 둔 응답과 요청 기록을 가진 연결."""

    def __init__(self, response: bytes) -> None:
        self._unread = memoryview(response)
        self.sent = bytearray()
        self.tls_hostname: str | None = None
        self.closed = False

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        data = bytes(self._unread[:max_bytes])
        self._unread = self._unread[len(data) :]
        return data

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self.sent += buffer

    def close(self) -> None:
        self.closed = True

    def start_tls(
        self,
        ssl_context: ssl.SSLContext,
        server_hostname: str | None = None,
        timeout: float | None = None,
    ) -> httpcore2.NetworkStream:
        self.tls_hostname = server_hostname
        return self

    def get_extra_info(self, info: str) -> Any:
        return None


class FakeNetwork(httpcore2.NetworkBackend):
    """주소마다 연결 순서대로 돌려줄 응답을 정해 둔 가짜 네트워크. 연결을 모두 기록한다."""

    def __init__(self, responses: dict[str, list[bytes]]) -> None:
        self._responses = responses
        self.connections: list[tuple[str, int]] = []
        self.streams: list[FakeStream] = []

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[httpcore2.SOCKET_OPTION] | None = None,
    ) -> httpcore2.NetworkStream:
        self.connections.append((host, port))
        if not self._responses.get(host):
            raise httpcore2.ConnectError("연결할 수 없는 주소")
        stream = FakeStream(self._responses[host].pop(0))
        self.streams.append(stream)
        return stream


class FakeResolver:
    """호스트 이름마다 정해 둔 주소 목록을 돌려주는 가짜 DNS 해석기. 질의한 이름을 기록한다."""

    def __init__(self, answers: dict[str, list[str]]) -> None:
        self._answers = answers
        self.queries: list[str] = []

    def __call__(self, host: str, port: int) -> list[str]:
        self.queries.append(host)
        if host not in self._answers:
            raise socket.gaierror(socket.EAI_NONAME, "이름을 찾을 수 없음")
        return self._answers[host]


def make_fetcher(network: FakeNetwork, resolver: FakeResolver | None = None) -> SafeLinkFetcher:
    """example.com이 PUBLIC_IP로 해석되는 조회기를 만든다."""
    return SafeLinkFetcher(
        resolver=resolver or FakeResolver({HOST: [PUBLIC_IP]}), network_backend=network
    )


def fetch_page(response: bytes) -> LinkMetadata:
    network = FakeNetwork({PUBLIC_IP: [response]})
    return make_fetcher(network).fetch(URL)


def redirect(location: str, status: int = 302) -> bytes:
    return http_response(status=status, content_type=None, headers={"Location": location})


OK_PAGE = http_response(html_page("<title>○○커피</title>"))


def failure_of(fetcher: SafeLinkFetcher, url: str) -> FetchFailure:
    with pytest.raises(LinkFetchError) as caught:
        fetcher.fetch(url)
    return caught.value.reason


# 공개 메타데이터(og:title, og:description, title)만 읽고 설명은 저장하지 않음


def test_reads_og_title_and_og_description() -> None:
    page = html_page(
        '<meta property="og:title" content="○○커피 해운대점">'
        '<meta property="og:description" content="📍부산 해운대구 ○○커피">'
        "<title>네이버 블로그</title>"
    )

    metadata = fetch_page(http_response(page))

    assert metadata == LinkMetadata(title="○○커피 해운대점", description="📍부산 해운대구 ○○커피")


@pytest.mark.parametrize(
    "og_title",
    ["", '<meta property="og:title" content="  ">'],
    ids=["og:title 없음", "og:title 빈 값"],
)
def test_uses_title_tag_without_og_title(og_title: str) -> None:
    page = html_page(f"{og_title}<title>○○커피 해운대점</title>")

    assert fetch_page(http_response(page)).title == "○○커피 해운대점"


def test_ignores_other_meta_tags_and_body_text() -> None:
    page = html_page(
        '<meta name="description" content="일반 설명">'
        '<meta name="twitter:title" content="트위터 제목">'
        '<meta property="og:image" content="https://example.com/a.jpg">',
        body="<h1>본문 제목</h1><p>본문</p>",
    )

    assert fetch_page(http_response(page)) == LinkMetadata(title=None, description=None)


@pytest.mark.parametrize(
    ("body", "title"),
    [
        ("<svg><title>검색 아이콘</title></svg>", None),
        ("<math><title>수식</title></math>", None),
        ('<template><meta property="og:title" content="미리보기"></template>', None),
        ("<template><title>본문 틀</title></template>", None),
        ("<svg/><title>○○커피</title>", "○○커피"),
        ("<svg><title>검색 아이콘</title></svg><title>○○커피</title>", "○○커피"),
    ],
    ids=["SVG", "MathML", "template meta", "template title", "빈 SVG", "SVG 뒤의 HTML title"],
)
def test_reads_only_document_metadata(body: str, title: str | None) -> None:
    page = html_page("", body=body)

    assert fetch_page(http_response(page)).title == title


def test_collapses_whitespace_and_reads_character_references() -> None:
    page = html_page("<title>\n  ○○커피 &amp; 베이커리\n\t해운대점  </title>")

    assert fetch_page(http_response(page)).title == "○○커피 & 베이커리 해운대점"


def test_cuts_title_to_200_characters() -> None:
    # Share.meta_title은 200자 이하다(api.md 6.7).
    page = html_page(f'<meta property="og:title" content="{"가" * 250}">')

    assert fetch_page(http_response(page)).title == "가" * 200


def test_trims_title_after_truncation() -> None:
    prefix = "가" * 199
    assert fetch_page(http_response(html_page(f"<title>{prefix} 나</title>"))).title == prefix


@pytest.mark.parametrize("value", [b"abc", b"42, 42", b"9" * 4301], ids=["text", "list", "long"])
def test_invalid_content_length_becomes_link_fetch_error(value: bytes) -> None:
    response = httpcore2.Response(200, headers=[(b"content-length", value)], content=b"")
    with pytest.raises(LinkFetchError) as error:
        link_fetcher._read_body(response)
    assert error.value.reason == FetchFailure.NETWORK


def test_dns_exception_cause_is_suppressed() -> None:
    def fail_dns(host: str, port: int) -> list[str]:
        raise OSError(host)

    with pytest.raises(LinkFetchError) as error:
        SafeLinkFetcher(resolver=fail_dns).fetch("https://example.com/private")
    assert error.value.reason == FetchFailure.NETWORK
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__


@pytest.mark.parametrize(
    ("page", "content_type"),
    [
        (html_page("<title>○○커피\x00해운대점</title>"), "text/html; charset=utf-8"),
        (
            html_page('<meta property="og:title" content="○○커피\x00해운대점">'),
            "text/html; charset=utf-8",
        ),
        (
            "<html><head><title>○○커피\ud800해운대점</title></head></html>".encode("utf-7"),
            "text/html; charset=utf-7",
        ),
    ],
    ids=["title 태그의 NUL", "og:title의 NUL", "짝 없는 서로게이트"],
)
def test_replaces_characters_that_cannot_be_stored_in_title(page: bytes, content_type: str) -> None:
    # PostgreSQL 문자열은 NUL을 담지 못하고, 짝 없는 서로게이트는 UTF-8로 바꿀 수 없다.
    # HTML 파서가 제목의 NUL을 바꾸듯 U+FFFD로 바꾼다.
    metadata = fetch_page(http_response(page, content_type=content_type))

    assert metadata.title == "○○커피�해운대점"


def test_title_is_utf8_text_that_fits_meta_title() -> None:
    # Share.meta_title은 PostgreSQL의 200자 이하 문자열이다(api.md 6.7).
    title = "\x00가\ud800 " * 100
    page = f'<html><head><meta property="og:title" content="{title}"></head></html>'

    metadata = fetch_page(
        http_response(page.encode("utf-7"), content_type="text/html; charset=utf-7")
    )

    assert metadata.title is not None
    assert len(metadata.title) <= 200
    assert "\x00" not in metadata.title
    assert metadata.title.encode("utf-8").decode("utf-8") == metadata.title


def test_keeps_description_out_of_repr() -> None:
    # 설명은 단서 추출에만 쓰고 저장하지 않는다(NFR-007). 로그로도 남지 않게 repr에서 뺀다.
    metadata = LinkMetadata(title="○○커피", description="게시물 설명 원문")

    assert "게시물 설명 원문" not in repr(metadata)
    assert metadata.description == "게시물 설명 원문"


@pytest.mark.parametrize(
    ("content_type", "head"),
    [
        ("text/html; charset=EUC-KR", ""),
        ("text/html", '<meta charset="euc-kr">'),
        ("text/html", '<meta http-equiv="Content-Type" content="text/html; charset=euc-kr">'),
        ("text/html", '<meta content="text/html; charset=euc-kr" http-equiv="Content-Type">'),
        ("text/html", ""),
    ],
    ids=["헤더 charset", "meta charset", "meta http-equiv", "meta http-equiv 뒤", "선언 없음"],
)
def test_reads_euc_kr_page(content_type: str, head: str) -> None:
    page = f"<html><head>{head}<title>{KOREAN_TITLE}</title></head></html>".encode("cp949")

    metadata = fetch_page(http_response(page, content_type=content_type))

    assert metadata.title == KOREAN_TITLE


@pytest.mark.parametrize(
    ("content_type", "head"),
    [
        ("text/html", ""),
        ("text/html; charset=idna", ""),
        ("text/html", '<meta charset="base64">'),
        ("text/html", '<meta charset="utf-8\x00">'),
    ],
    ids=[
        "선언 없음",
        "헤더의 쓸 수 없는 charset",
        "meta의 쓸 수 없는 charset",
        "meta charset의 NUL",
    ],
)
def test_reads_utf8_page_without_usable_charset(content_type: str, head: str) -> None:
    page = html_page(f"{head}<title>{KOREAN_TITLE}</title>")

    metadata = fetch_page(http_response(page, content_type=content_type))

    assert metadata.title == KOREAN_TITLE


@pytest.mark.parametrize(
    "head",
    [
        '<meta name="description" content="charset=euc-kr 문서를 UTF-8로 옮기는 법">',
        '<meta name="description" content="<meta charset=euc-kr> 태그 설명">',
        '<!-- <meta charset="euc-kr"> -->',
        '<meta http-equiv="refresh" content="text/html; charset=euc-kr">',
    ],
    ids=["다른 meta의 설명", "속성 값 속 meta 태그", "주석 속 meta 태그", "content-type 아님"],
)
def test_reads_only_charset_declaration(head: str) -> None:
    # 인코딩 선언은 meta의 charset 속성과 http-equiv="content-type"인 meta의 content뿐이다
    # (HTML Standard의 사전 검사). 그 앞에 'charset'이 든 다른 글이 있어도 실제 선언을 따른다.
    page = html_page(f'{head}<meta charset="utf-8"><title>{KOREAN_TITLE}</title>')

    metadata = fetch_page(http_response(page, content_type="text/html"))

    assert metadata.title == KOREAN_TITLE


@pytest.mark.parametrize(
    "head",
    [
        '<meta charset="unknown"><meta charset="windows-1252">',
        '<meta charset="base64"><meta charset="windows-1252">',
        '<meta charset="x-user-defined">',
    ],
)
def test_prescans_for_usable_legacy_meta_charset(head: str) -> None:
    page = f"<html><head>{head}<title>Café</title></head></html>".encode("cp1252")

    assert fetch_page(http_response(page, content_type="text/html")).title == "Café"


def test_reads_utf8_for_utf16_meta_charset_without_bom() -> None:
    page = html_page(f'<meta charset="utf-16le"><title>{KOREAN_TITLE}</title>')

    assert fetch_page(http_response(page, content_type="text/html")).title == KOREAN_TITLE


@pytest.mark.parametrize(
    ("encoding", "content_type"),
    [
        ("utf-8", "text/html; charset=euc-kr"),
        ("utf-16-le", "text/html"),
        ("utf-16-be", "text/html"),
    ],
    ids=["UTF-8 BOM과 다른 헤더 charset", "UTF-16LE BOM", "UTF-16BE BOM"],
)
def test_reads_encoding_from_byte_order_mark(encoding: str, content_type: str) -> None:
    # BOM은 HTTP 헤더의 charset과 meta 선언보다 먼저 본다(HTML Standard).
    page = f"﻿<html><head><title>{KOREAN_TITLE}</title></head></html>".encode(encoding)

    metadata = fetch_page(http_response(page, content_type=content_type))

    assert metadata.title == KOREAN_TITLE


def test_reads_page_without_content_type() -> None:
    page = html_page("<title>○○커피</title>")

    assert fetch_page(http_response(page, content_type=None)).title == "○○커피"


@pytest.mark.parametrize("content_type", ["application/json", "image/jpeg", "text/plain"])
def test_rejects_non_html_response(content_type: str) -> None:
    network = FakeNetwork({PUBLIC_IP: [http_response(b"{}", content_type=content_type)]})

    assert failure_of(make_fetcher(network), URL) == FetchFailure.UNSUPPORTED


@pytest.mark.parametrize("status", [404, 500])
def test_rejects_error_status(status: int) -> None:
    page = html_page("<title>오류</title>")
    network = FakeNetwork({PUBLIC_IP: [http_response(page, status=status)]})

    assert failure_of(make_fetcher(network), URL) == FetchFailure.HTTP_ERROR


def test_reports_connection_failure() -> None:
    network = FakeNetwork({})

    assert failure_of(make_fetcher(network), URL) == FetchFailure.NETWORK


def test_does_not_follow_oembed_link_in_page() -> None:
    # 페이지가 알려 주는 다른 주소(oEmbed 등)는 따라가지 않는다(설계서 16.3).
    page = html_page(
        '<meta property="og:title" content="○○커피">'
        '<link rel="alternate" type="application/json+oembed" '
        'href="https://oembed.example.com/?url=https://example.com/post">'
    )
    resolver = FakeResolver({HOST: [PUBLIC_IP], "oembed.example.com": [OTHER_PUBLIC_IP]})
    network = FakeNetwork(
        {
            PUBLIC_IP: [http_response(page)],
            OTHER_PUBLIC_IP: [http_response(b"{}", content_type="application/json")],
        }
    )

    metadata = make_fetcher(network, resolver).fetch(URL)

    assert metadata.title == "○○커피"
    assert resolver.queries == [HOST]
    assert network.connections == [(PUBLIC_IP, 443)]


# 예외: 사설·내부 주소 차단(처음 주소, 리다이렉트마다, DNS 해석 결과), 해석한 IP로만 연결

BLOCKED_ADDRESSES = [
    "127.0.0.1",  # 루프백
    "169.254.169.254",  # 링크 로컬(클라우드 인스턴스 메타데이터)
    "10.0.0.1",  # 사설망
    "172.16.0.1",
    "192.168.0.1",
    "0.0.0.0",  # 이 호스트. 연결하면 루프백으로 간다
    "100.64.0.1",  # 통신사 공유 주소(CGNAT)
    "224.0.0.1",  # 멀티캐스트
    "::1",  # IPv6 루프백
    "fe80::1",  # IPv6 링크 로컬
    "fc00::1",  # IPv6 고유 로컬(ULA)
    "fec0::1",  # IPv6 사이트 로컬(폐기된 내부 대역)
    "::ffff:127.0.0.1",  # IPv4 매핑 IPv6 주소의 루프백
    "::ffff:8.8.8.8",  # IPv4 매핑 IPv6 주소는 공인 주소여도 막는다(OWASP 최소 차단 목록)
    "64:ff9b::7f00:1",  # NAT64 주소(안의 IPv4는 127.0.0.1)
]


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1", "http://169.254.169.254/latest/meta-data/"],
    ids=["루프백", "메타데이터"],
)
def test_blocks_internal_ip_link_tc18(url: str) -> None:
    resolver = FakeResolver({})
    network = FakeNetwork({"127.0.0.1": [OK_PAGE], "169.254.169.254": [OK_PAGE]})

    assert failure_of(make_fetcher(network, resolver), url) == FetchFailure.BLOCKED
    assert network.connections == []


@pytest.mark.parametrize("address", BLOCKED_ADDRESSES)
def test_blocks_link_written_with_blocked_address(address: str) -> None:
    host = f"[{address}]" if ":" in address else address
    network = FakeNetwork({address: [OK_PAGE]})

    assert failure_of(make_fetcher(network), f"http://{host}/") == FetchFailure.BLOCKED
    assert network.connections == []


@pytest.mark.parametrize("address", BLOCKED_ADDRESSES)
def test_blocks_host_resolving_to_blocked_address(address: str) -> None:
    network = FakeNetwork({address: [OK_PAGE]})

    fetcher = make_fetcher(network, FakeResolver({HOST: [address]}))

    assert failure_of(fetcher, URL) == FetchFailure.BLOCKED
    assert network.connections == []


def test_blocks_host_when_any_resolved_address_is_internal() -> None:
    network = FakeNetwork({PUBLIC_IP: [OK_PAGE], "10.0.0.1": [OK_PAGE]})

    fetcher = make_fetcher(network, FakeResolver({HOST: [PUBLIC_IP, "10.0.0.1"]}))

    assert failure_of(fetcher, URL) == FetchFailure.BLOCKED
    assert network.connections == []


@pytest.mark.parametrize(
    "url", ["ftp://example.com/a", "file:///etc/passwd", "gopher://example.com/"]
)
def test_blocks_link_that_is_not_http(url: str) -> None:
    resolver = FakeResolver({HOST: [PUBLIC_IP]})
    network = FakeNetwork({PUBLIC_IP: [OK_PAGE]})

    assert failure_of(make_fetcher(network, resolver), url) == FetchFailure.BLOCKED
    assert resolver.queries == []
    assert network.connections == []


@pytest.mark.parametrize(
    "url", ["https://test:password@example.com/", "https://example.com:65536/"]
)
def test_blocks_invalid_http_authority(url: str) -> None:
    resolver = FakeResolver({HOST: [PUBLIC_IP]})
    network = FakeNetwork({PUBLIC_IP: [OK_PAGE]})

    assert failure_of(make_fetcher(network, resolver), url) == FetchFailure.BLOCKED
    assert resolver.queries == []
    assert network.connections == []


def test_reports_dns_failure() -> None:
    network = FakeNetwork({PUBLIC_IP: [OK_PAGE]})

    assert failure_of(make_fetcher(network, FakeResolver({})), URL) == FetchFailure.NETWORK


def test_connects_only_to_resolved_address() -> None:
    network = FakeNetwork({PUBLIC_IP: [OK_PAGE]})

    metadata = make_fetcher(network).fetch(URL)

    assert metadata.title == "○○커피"
    assert network.connections == [(PUBLIC_IP, 443)]
    # 연결 주소만 바꾼다. 요청의 Host와 TLS 인증서 확인(SNI)은 원래 호스트 이름이다.
    request = bytes(network.streams[0].sent)
    assert request.startswith(b"GET /post HTTP/1.1\r\n")
    assert b"\r\nhost: example.com\r\n" in request.lower()
    assert network.streams[0].tls_hostname == HOST


def test_connects_to_public_ipv6_address() -> None:
    address = "2606:4700:4700::1111"
    network = FakeNetwork({address: [OK_PAGE]})

    metadata = make_fetcher(network, FakeResolver({HOST: [address]})).fetch(URL)

    assert metadata.title == "○○커피"
    assert network.connections == [(address, 443)]


def test_dns_rebinding_cannot_change_connected_address() -> None:
    # 검사를 마친 뒤 같은 이름의 DNS 응답이 내부 주소로 바뀌어도 검사한 IP로만 연결한다.
    answers = iter([[PUBLIC_IP], ["127.0.0.1"]])

    def rebinding_dns(host: str, port: int) -> list[str]:
        return next(answers)

    network = FakeNetwork({PUBLIC_IP: [OK_PAGE], "127.0.0.1": [OK_PAGE]})
    fetcher = SafeLinkFetcher(resolver=rebinding_dns, network_backend=network)

    assert fetcher.fetch(URL).title == "○○커피"
    assert network.connections == [(PUBLIC_IP, 443)]


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
def test_follows_redirect_to_public_address(status: int) -> None:
    # 단축 링크(naver.me, kko.to)는 리다이렉트로 원래 페이지에 간다.
    resolver = FakeResolver({"naver.me": [OTHER_PUBLIC_IP], HOST: [PUBLIC_IP]})
    network = FakeNetwork({OTHER_PUBLIC_IP: [redirect(URL, status)], PUBLIC_IP: [OK_PAGE]})

    metadata = make_fetcher(network, resolver).fetch("https://naver.me/abc")

    assert metadata.title == "○○커피"
    assert network.connections == [(OTHER_PUBLIC_IP, 443), (PUBLIC_IP, 443)]


def test_follows_relative_redirect_on_same_host() -> None:
    network = FakeNetwork({PUBLIC_IP: [redirect("/final"), OK_PAGE]})

    metadata = make_fetcher(network).fetch(URL)

    assert metadata.title == "○○커피"
    request = bytes(network.streams[1].sent)
    assert request.startswith(b"GET /final HTTP/1.1\r\n")
    assert b"\r\nhost: example.com\r\n" in request.lower()


@pytest.mark.parametrize(
    "location",
    [
        "http://127.0.0.1/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
        "http://internal.example/",
        "file:///etc/passwd",
    ],
)
def test_blocks_redirect_to_internal_address(location: str) -> None:
    resolver = FakeResolver({HOST: [PUBLIC_IP], "internal.example": ["10.0.0.1"]})
    network = FakeNetwork(
        {
            PUBLIC_IP: [redirect(location)],
            "127.0.0.1": [OK_PAGE],
            "169.254.169.254": [OK_PAGE],
            "::1": [OK_PAGE],
            "10.0.0.1": [OK_PAGE],
        }
    )

    assert failure_of(make_fetcher(network, resolver), URL) == FetchFailure.BLOCKED
    assert network.connections == [(PUBLIC_IP, 443)]


@pytest.mark.parametrize(
    "url",
    [
        "https://www.instagram.com/p/XXXXXXXX/",
        "https://instagram.com/reel/XXXXXXXX",
        "https://WWW.INSTAGRAM.COM./p/XXXXXXXX/",
        "https://blog.naver.com/vamos/1",
        "https://m.blog.naver.com/vamos/1",
    ],
)
def test_does_not_fetch_instagram_or_naver_blog_link(url: str) -> None:
    """인스타그램과 네이버 블로그는 약관이 허가 없는 자동 수집을 제한한다(D51)."""
    resolver = FakeResolver(
        {
            "www.instagram.com": [PUBLIC_IP],
            "instagram.com": [PUBLIC_IP],
            "blog.naver.com": [PUBLIC_IP],
            "m.blog.naver.com": [PUBLIC_IP],
        }
    )
    network = FakeNetwork({PUBLIC_IP: [OK_PAGE]})

    assert failure_of(make_fetcher(network, resolver), url) == FetchFailure.BLOCKED
    assert (resolver.queries, network.connections) == ([], [])


@pytest.mark.parametrize(
    "location", ["https://www.instagram.com/p/XXXXXXXX/", "https://m.blog.naver.com/vamos/1"]
)
def test_does_not_follow_redirect_to_instagram_or_naver_blog(location: str) -> None:
    resolver = FakeResolver(
        {
            HOST: [PUBLIC_IP],
            "www.instagram.com": [OTHER_PUBLIC_IP],
            "m.blog.naver.com": [OTHER_PUBLIC_IP],
        }
    )
    network = FakeNetwork({PUBLIC_IP: [redirect(location)], OTHER_PUBLIC_IP: [OK_PAGE]})

    assert failure_of(make_fetcher(network, resolver), URL) == FetchFailure.BLOCKED
    assert network.connections == [(PUBLIC_IP, 443)]
    assert resolver.queries == [HOST]


# 예외: 리다이렉트 3회, 응답 1MB, 3초 제한


def test_follows_exactly_three_redirects() -> None:
    network = FakeNetwork(
        {PUBLIC_IP: [redirect("/one"), redirect("/two"), redirect("/three"), OK_PAGE]}
    )

    assert make_fetcher(network).fetch(URL).title == "○○커피"
    assert len(network.connections) == 4


def test_stops_before_resolving_the_fourth_redirect() -> None:
    resolver = FakeResolver({HOST: [PUBLIC_IP], "next.example": [OTHER_PUBLIC_IP]})
    network = FakeNetwork(
        {
            PUBLIC_IP: [
                redirect("/one"),
                redirect("/two"),
                redirect("/three"),
                redirect("https://next.example/four"),
            ]
        }
    )

    assert failure_of(make_fetcher(network, resolver), URL) == FetchFailure.REDIRECT_LIMIT
    assert resolver.queries == [HOST] * 4
    assert len(network.connections) == 4
    assert all(stream.closed for stream in network.streams)


def test_accepts_body_at_size_limit() -> None:
    body = html_page("<title>카페</title>").ljust(1_000_000)

    assert fetch_page(http_response(body)).title == "카페"


def test_rejects_content_length_over_size_limit() -> None:
    response = http_response(headers={"Content-Length": "1000001"})
    network = FakeNetwork({PUBLIC_IP: [response]})

    assert failure_of(make_fetcher(network), URL) == FetchFailure.RESPONSE_TOO_LARGE
    assert network.streams[0].closed


def test_rejects_chunked_body_over_size_limit() -> None:
    body = b" " * 1_000_001
    response = (
        b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nTransfer-Encoding: chunked\r\n\r\n"
        + f"{len(body):x}\r\n".encode()
        + body
        + b"\r\n0\r\n\r\n"
    )
    network = FakeNetwork({PUBLIC_IP: [response]})

    assert failure_of(make_fetcher(network), URL) == FetchFailure.RESPONSE_TOO_LARGE
    assert network.streams[0].closed


def test_requests_uncompressed_body_and_rejects_compressed_response() -> None:
    response = http_response(headers={"Content-Encoding": "gzip"})
    network = FakeNetwork({PUBLIC_IP: [response]})

    assert failure_of(make_fetcher(network), URL) == FetchFailure.UNSUPPORTED
    assert b"\r\naccept-encoding: identity\r\n" in bytes(network.streams[0].sent).lower()


def test_timeout_includes_dns_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    started = Event()
    release = Event()

    def slow_dns(host: str, port: int) -> list[str]:
        started.set()
        release.wait()
        return [PUBLIC_IP]

    monkeypatch.setattr(link_fetcher, "_FETCH_TIMEOUT", 0.1)
    network = FakeNetwork({PUBLIC_IP: [OK_PAGE]})
    fetcher = SafeLinkFetcher(resolver=slow_dns, network_backend=network)

    with ThreadPoolExecutor(max_workers=1) as workers:
        monkeypatch.setattr(link_fetcher, "_FETCH_POOL", workers)
        try:
            assert failure_of(fetcher, URL) == FetchFailure.TIMEOUT
            assert started.is_set()
            assert network.connections == []
        finally:
            release.set()


def test_rejects_new_fetch_when_dns_fills_all_slots_until_a_job_finishes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = Barrier(17)
    release_dns = Event()
    slot_released = Event()
    slots = BoundedSemaphore(link_fetcher._MAX_CONCURRENT_FETCHES)
    release_slot = slots.release

    def slow_dns(host: str, port: int) -> list[str]:
        started.wait(timeout=5)
        release_dns.wait()
        return [PUBLIC_IP]

    def signal_released_slot() -> None:
        release_slot()
        slot_released.set()

    monkeypatch.setattr(slots, "release", signal_released_slot)
    monkeypatch.setattr(link_fetcher, "_FETCH_SLOTS", slots)
    monkeypatch.setattr(link_fetcher, "_FETCH_TIMEOUT", 1.0)
    network = FakeNetwork({})
    slow_fetcher = SafeLinkFetcher(resolver=slow_dns, network_backend=network)
    fast_fetcher = make_fetcher(FakeNetwork({PUBLIC_IP: [OK_PAGE]}))

    with ThreadPoolExecutor(max_workers=16) as workers, ThreadPoolExecutor(max_workers=16) as calls:
        monkeypatch.setattr(link_fetcher, "_FETCH_POOL", workers)
        try:
            pending = [calls.submit(failure_of, slow_fetcher, URL) for _ in range(16)]
            started.wait(timeout=5)
            assert all(call.result(timeout=5) == FetchFailure.TIMEOUT for call in pending)
            rejected = calls.submit(failure_of, fast_fetcher, URL)
            assert rejected.result(timeout=0.5) == FetchFailure.NETWORK
        finally:
            release_dns.set()
        assert slot_released.wait(timeout=5)
        assert fast_fetcher.fetch(URL).title == "○○커피"
    assert network.connections == []


def test_uses_one_deadline_across_redirect_and_body_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 100.0
    expected_timeouts = [3.0, 2.0, 1.0]
    read = FakeStream.read

    def slow_read(stream: FakeStream, max_bytes: int, timeout: float | None = None) -> bytes:
        nonlocal now
        assert timeout == expected_timeouts.pop(0)
        now += 1.0
        return read(stream, max_bytes, timeout)

    page = http_response(html_page("<title>카페</title>").ljust(200_000))
    network = FakeNetwork({PUBLIC_IP: [redirect("/final"), page]})
    monkeypatch.setattr(link_fetcher, "monotonic", lambda: now)
    monkeypatch.setattr(FakeStream, "read", slow_read)

    with pytest.raises(LinkFetchError) as caught:
        make_fetcher(network)._fetch(URL, deadline=103.0)
    assert caught.value.reason == FetchFailure.TIMEOUT
    assert not expected_timeouts
    assert all(stream.closed for stream in network.streams)


def test_http_fetcher_requires_explicit_environment_setting(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LINK_FETCHER", raising=False)
    assert build_link_metadata_fetcher().fetch(URL) == LinkMetadata(title=None)

    monkeypatch.setenv("LINK_FETCHER", "http")
    get_settings.cache_clear()
    assert isinstance(build_link_metadata_fetcher(), SafeLinkFetcher)


def test_http_fetcher_is_enabled_from_env_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """R-1. 다른 설정처럼 server/.env의 LINK_FETCHER도 읽는다."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LINK_FETCHER", raising=False)
    (tmp_path / ".env").write_text("LINK_FETCHER=http\n", encoding="utf-8")

    assert isinstance(build_link_metadata_fetcher(), SafeLinkFetcher)
