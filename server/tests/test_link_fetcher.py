"""링크 메타데이터 조회(R-02) 테스트.

실제 네트워크를 쓰지 않는다. FakeNetwork(가짜 네트워크 백엔드)가 정해 둔 HTTP 응답을 돌려준다.
"""

import ssl
from collections.abc import Iterable
from http import HTTPStatus
from typing import Any

import httpcore2
import pytest

from vamos.resolver.link_fetcher import (
    FetchFailure,
    LinkFetchError,
    LinkMetadata,
    SafeLinkFetcher,
)

HOST = "example.com"
URL = f"https://{HOST}/post"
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
    """연결 하나. 정해 둔 응답을 한 번에 돌려주고, 보낸 요청과 TLS 호스트 이름을 기록한다."""

    def __init__(self, response: bytes) -> None:
        self._unread = [response]
        self.sent = bytearray()
        self.tls_hostname: str | None = None

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        return self._unread.pop(0) if self._unread else b""

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self.sent += buffer

    def close(self) -> None:
        pass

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


def fetch_page(response: bytes) -> LinkMetadata:
    network = FakeNetwork({HOST: [response]})
    return SafeLinkFetcher(network_backend=network).fetch(URL)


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


def test_collapses_whitespace_and_reads_character_references() -> None:
    page = html_page("<title>\n  ○○커피 &amp; 베이커리\n\t해운대점  </title>")

    assert fetch_page(http_response(page)).title == "○○커피 & 베이커리 해운대점"


def test_cuts_title_to_200_characters() -> None:
    # Share.meta_title은 200자 이하다(api.md 6.7).
    page = html_page(f'<meta property="og:title" content="{"가" * 250}">')

    assert fetch_page(http_response(page)).title == "가" * 200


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
        ("text/html", ""),
    ],
    ids=["헤더 charset", "meta charset", "meta http-equiv", "선언 없음"],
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
    ],
    ids=["선언 없음", "헤더의 쓸 수 없는 charset", "meta의 쓸 수 없는 charset"],
)
def test_reads_utf8_page_without_usable_charset(content_type: str, head: str) -> None:
    page = html_page(f"{head}<title>{KOREAN_TITLE}</title>")

    metadata = fetch_page(http_response(page, content_type=content_type))

    assert metadata.title == KOREAN_TITLE


def test_reads_page_without_content_type() -> None:
    page = html_page("<title>○○커피</title>")

    assert fetch_page(http_response(page, content_type=None)).title == "○○커피"


@pytest.mark.parametrize("content_type", ["application/json", "image/jpeg", "text/plain"])
def test_rejects_non_html_response(content_type: str) -> None:
    network = FakeNetwork({HOST: [http_response(b"{}", content_type=content_type)]})

    assert failure_of(SafeLinkFetcher(network_backend=network), URL) == FetchFailure.UNSUPPORTED


@pytest.mark.parametrize("status", [404, 500])
def test_rejects_error_status(status: int) -> None:
    page = html_page("<title>오류</title>")
    network = FakeNetwork({HOST: [http_response(page, status=status)]})

    assert failure_of(SafeLinkFetcher(network_backend=network), URL) == FetchFailure.HTTP_ERROR


def test_reports_connection_failure() -> None:
    network = FakeNetwork({})

    assert failure_of(SafeLinkFetcher(network_backend=network), URL) == FetchFailure.NETWORK


def test_reads_instagram_page_without_oembed() -> None:
    # 인스타그램 oEmbed는 메타데이터 추출이 금지돼 쓰지 않는다(설계서 16.3).
    page = html_page(
        '<meta property="og:title" content="○○커피 on Instagram">'
        '<link rel="alternate" type="application/json+oembed" '
        'href="https://api.instagram.com/oembed/?url=https://www.instagram.com/p/ABC/">'
    )
    network = FakeNetwork({"www.instagram.com": [http_response(page)]})

    metadata = SafeLinkFetcher(network_backend=network).fetch("https://www.instagram.com/p/ABC/")

    assert metadata.title == "○○커피 on Instagram"
    assert network.connections == [("www.instagram.com", 443)]
