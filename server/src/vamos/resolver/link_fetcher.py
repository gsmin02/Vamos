"""링크의 공개 메타데이터를 읽는다(R-02).

DB와 API 없이 쓰는 순수 모듈이다. 기본 해석(S-06)은 LinkMetadataFetcher 타입에 의존하고,
실행할 때는 SafeLinkFetcher를 쓴다. 메타데이터를 얻지 못하면 LinkFetchError이고, 기본 해석은
메타데이터 없이 공유 텍스트의 단서로 이어 간다(설계서 11장).

읽는 값은 og:title, og:description, title뿐이다. 인스타그램 oEmbed처럼 페이지가 알려 주는 다른
주소는 따라가지 않는다(설계서 16.3).
"""

import codecs
import re
from dataclasses import dataclass, field
from enum import StrEnum
from html.parser import HTMLParser
from typing import Protocol

import httpcore2
import httpx2

MAX_TITLE_LENGTH = 200  # Share.meta_title(api.md 6.7)

_REQUEST_HEADERS = [
    (b"User-Agent", b"Mozilla/5.0 (compatible; VamosLinkPreview/0.1)"),
    (b"Accept", b"text/html,application/xhtml+xml"),
]
_HTML_MEDIA_TYPES = frozenset({"text/html", "application/xhtml+xml"})
# HTML Standard의 인코딩 사전 검사처럼 본문 앞 1024바이트에서 meta의 charset을 찾는다.
_PRESCAN_BYTES = 1024
_META_CHARSET = re.compile(rb"<meta[^>]+charset\s*=\s*[\"']?\s*([\w.:-]+)", re.IGNORECASE)


@dataclass(frozen=True)
class LinkMetadata:
    """링크의 공개 메타데이터.

    title은 og:title, 없으면 title 태그이고 200자까지다. Share.meta_title로 저장한다.
    description은 og:description이다. 단서 추출에만 쓰고 DB와 캐시에 저장하지 않는다
    (NFR-007, D26). 로그에도 남지 않도록 repr에서 뺀다.
    """

    title: str | None
    description: str | None = field(default=None, repr=False)


class FetchFailure(StrEnum):
    """메타데이터를 얻지 못한 이유."""

    UNSUPPORTED = "UNSUPPORTED"  # HTML이 아닌 응답
    HTTP_ERROR = "HTTP_ERROR"  # 2xx가 아닌 응답
    NETWORK = "NETWORK"  # 연결 실패, HTTP 프로토콜 오류


class LinkFetchError(Exception):
    """링크의 메타데이터를 얻지 못했다. 메시지에는 링크 원문을 넣지 않는다(설계서 16.1 로그)."""

    def __init__(self, reason: FetchFailure) -> None:
        super().__init__(reason.value)
        self.reason = reason


class LinkMetadataFetcher(Protocol):
    """링크 메타데이터 조회 인터페이스(설계서 11.1)."""

    def fetch(self, url: str) -> LinkMetadata: ...


class SafeLinkFetcher:
    """링크를 GET으로 한 번 조회해 공개 메타데이터를 읽는다.

    network_backend는 연결을 여는 httpcore2 네트워크 백엔드다. 테스트는 가짜를 넣는다.
    """

    def __init__(self, network_backend: httpcore2.NetworkBackend | None = None) -> None:
        self._network = network_backend or httpcore2.SyncBackend()
        self._ssl_context = httpcore2.default_ssl_context()

    def fetch(self, url: str) -> LinkMetadata:
        """링크의 메타데이터를 읽는다. 얻지 못하면 LinkFetchError다."""
        body, content_type = self._get(httpx2.URL(url))
        return _parse_metadata(_decode_html(body, content_type))

    def _get(self, url: httpx2.URL) -> tuple[bytes, str | None]:
        """HTML 응답의 본문과 Content-Type을 돌려준다."""
        headers = [(b"Host", url.netloc), *_REQUEST_HEADERS]
        try:
            with (
                httpcore2.ConnectionPool(
                    ssl_context=self._ssl_context, network_backend=self._network
                ) as pool,
                pool.stream("GET", _core_url(url), headers=headers) as response,
            ):
                if not 200 <= response.status < 300:
                    raise LinkFetchError(FetchFailure.HTTP_ERROR)
                content_type = _header(response.headers, b"content-type")
                if not _is_html(content_type):
                    raise LinkFetchError(FetchFailure.UNSUPPORTED)
                return b"".join(response.iter_stream()), content_type
        except (httpcore2.NetworkError, httpcore2.ProtocolError) as exc:
            raise LinkFetchError(FetchFailure.NETWORK) from exc


def _core_url(url: httpx2.URL) -> httpcore2.URL:
    return httpcore2.URL(
        scheme=url.raw_scheme, host=url.raw_host, port=url.port, target=url.raw_path
    )


def _header(headers: list[tuple[bytes, bytes]], name: bytes) -> str | None:
    """응답 헤더 값을 찾는다. 같은 이름이 여러 번 오면 첫 값이다."""
    for key, value in headers:
        if key.lower() == name:
            return value.decode("latin-1")
    return None


def _is_html(content_type: str | None) -> bool:
    """HTML 응답인지 본다. Content-Type이 없으면 HTML로 보고 읽어 본다."""
    if content_type is None:
        return True
    return content_type.split(";", 1)[0].strip().lower() in _HTML_MEDIA_TYPES


def _decode_html(body: bytes, content_type: str | None) -> str:
    """HTML 본문을 문자열로 바꾼다.

    HTTP 헤더의 charset, 본문 앞 meta의 charset 순서로 인코딩을 정한다(HTML Standard의 인코딩
    판단 순서). 선언이 없거나 쓸 수 없으면 UTF-8로 읽고, UTF-8이 아니면 한국어 페이지로 보고
    CP949로 읽는다.
    """
    for charset in (_charset_param(content_type), _meta_charset(body)):
        text = _decode_with(body, charset)
        if text is not None:
            return text
    try:
        return body.decode("utf-8")
    except UnicodeDecodeError:
        return body.decode("cp949", errors="replace")


def _charset_param(content_type: str | None) -> str | None:
    if content_type is None:
        return None
    for param in content_type.split(";")[1:]:
        name, _, value = param.partition("=")
        if name.strip().lower() == "charset":
            return value.strip().strip("\"'")
    return None


def _meta_charset(body: bytes) -> str | None:
    match = _META_CHARSET.search(body[:_PRESCAN_BYTES])
    return match.group(1).decode("ascii") if match else None


def _decode_with(body: bytes, charset: str | None) -> str | None:
    """선언된 charset으로 읽는다. 모르거나 글자 인코딩이 아닌 이름이면 None이다.

    WHATWG Encoding Standard처럼 EUC-KR은 그 확장인 CP949로 읽는다.
    """
    if not charset:
        return None
    try:
        codec = codecs.lookup(charset).name
        return body.decode("cp949" if codec == "euc_kr" else codec, errors="replace")
    except (LookupError, UnicodeError):
        return None


def _parse_metadata(html: str) -> LinkMetadata:
    parser = _MetaParser()
    parser.feed(html)
    parser.close()
    title = parser.og_title or parser.title
    return LinkMetadata(
        title=title[:MAX_TITLE_LENGTH] if title else None,
        description=parser.og_description,
    )


class _MetaParser(HTMLParser):
    """og:title, og:description, title만 모은다. 같은 값이 여러 번 오면 처음 것을 쓴다."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.og_title: str | None = None
        self.og_description: str | None = None
        self.title: str | None = None
        self._title_parts: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "meta":
            self._read_meta(dict(attrs))
        elif tag == "title" and self.title is None:
            self._title_parts = []

    def handle_data(self, data: str) -> None:
        if self._title_parts is not None:
            self._title_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "title" and self._title_parts is not None:
            self.title = _clean("".join(self._title_parts))
            self._title_parts = None

    def _read_meta(self, attrs: dict[str, str | None]) -> None:
        key = (attrs.get("property") or attrs.get("name") or "").lower()
        content = _clean(attrs.get("content"))
        if key == "og:title" and self.og_title is None:
            self.og_title = content
        elif key == "og:description" and self.og_description is None:
            self.og_description = content


def _clean(text: str | None) -> str | None:
    """연속 공백을 하나로 줄이고 앞뒤 공백을 지운다. 남는 글자가 없으면 None이다."""
    if text is None:
        return None
    return " ".join(text.split()) or None
