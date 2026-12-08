"""SSRF를 막으면서 링크의 공개 메타데이터를 읽는다(R-02).

DB와 API 없이 쓰는 순수 모듈이다. 기본 해석(S-06)은 LinkMetadataFetcher 타입에 의존하고,
실행할 때는 SafeLinkFetcher를 쓴다. 메타데이터를 얻지 못하면 LinkFetchError이고, 기본 해석은
메타데이터 없이 공유 텍스트의 단서로 이어 간다(설계서 11장).

읽는 값은 og:title, og:description, title뿐이다. 인스타그램 oEmbed처럼 페이지가 알려 주는 다른
주소는 따라가지 않는다(설계서 16.3).

SSRF 방어(NFR-006, 설계서 16.1): http/https 링크만 조회한다. 처음 주소와 리다이렉트할 주소마다
DNS를 해석하고, 해석한 주소가 모두 공인 주소일 때만 그 IP로 연결한다. 연결할 때 DNS를 다시
묻지 않으므로 검사 뒤 DNS 응답이 바뀌어도(DNS 재바인딩) 내부 주소로 가지 않는다.
"""

import codecs
import re
import socket
import ssl
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import StrEnum
from html.parser import HTMLParser
from ipaddress import IPv4Address, IPv6Address, ip_address
from threading import BoundedSemaphore
from time import monotonic
from typing import Any, Protocol

import httpcore2
import httpx2

from vamos.core.config import get_settings
from vamos.resolver.source_parser import SourceType, detect_source_type

MAX_TITLE_LENGTH = 200  # Share.meta_title(api.md 6.7)
# Share.meta_title(PostgreSQL)에 넣을 수 없는 글자. PostgreSQL 문자열은 NUL을 담지 못하고,
# 짝 없는 서로게이트는 UTF-8로 바꿀 수 없다.
_UNSTORABLE_CHARACTERS = re.compile("[\x00\ud800-\udfff]")

Resolver = Callable[[str, int], list[str]]
"""호스트 이름과 포트를 받아 IP 주소 목록을 돌려주는 DNS 해석기."""

_ALLOWED_SCHEMES = {"http": 80, "https": 443}  # 스킴과 기본 포트
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_MAX_REDIRECTS = 3
_MAX_BODY_BYTES = 1_000_000
_FETCH_TIMEOUT = 3.0
_MAX_CONCURRENT_FETCHES = 16
# 시스템 DNS는 중간에 취소할 수 없다. 끝나지 않은 조회가 있어도 스레드와 대기열이 늘지 않게 한다.
_FETCH_SLOTS = BoundedSemaphore(_MAX_CONCURRENT_FETCHES)
_FETCH_POOL = ThreadPoolExecutor(max_workers=_MAX_CONCURRENT_FETCHES)
_REQUEST_HEADERS = [
    (b"User-Agent", b"Mozilla/5.0 (compatible; VamosLinkPreview/0.1)"),
    (b"Accept", b"text/html,application/xhtml+xml"),
    (b"Accept-Encoding", b"identity"),
]
_HTML_MEDIA_TYPES = frozenset({"text/html", "application/xhtml+xml"})
_NON_DOCUMENT_CONTAINERS = frozenset({"svg", "math", "template"})
_BYTE_ORDER_MARKS = (
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
)
# HTML Standard의 인코딩 사전 검사(prescan)처럼 본문 앞 1024바이트에서 meta의 선언을 찾는다.
# 태그 이름을 읽은 뒤 속성을 '>'까지 하나씩 읽는다. 공백은 ASCII 공백(\t \n \f \r 스페이스)이다.
_PRESCAN_BYTES = 1024
_PRESCAN_TAG = re.compile(rb"<(?:(meta)(?=[\t\n\f\r /])|/?[a-z][^\t\n\f\r >]*)", re.IGNORECASE)
_PRESCAN_ATTRIBUTE = re.compile(
    rb"[\t\n\f\r /]*([^\t\n\f\r />][^\t\n\f\r />=]*)[\t\n\f\r ]*"
    rb"(?:=[\t\n\f\r ]*(\"[^\"]*\"|'[^']*'|[^\t\n\f\r >\"'][^\t\n\f\r >]*|(?=>)))?"
)
_PRESCAN_TAG_END = re.compile(rb"[\t\n\f\r /]*>")
_CONTENT_CHARSET = re.compile(rb"charset[\t\n\f\r ]*=[\t\n\f\r ]*", re.IGNORECASE)


@dataclass(frozen=True)
class LinkMetadata:
    """링크의 공개 메타데이터.

    title은 og:title, 없으면 title 태그이고 200자까지다. Share.meta_title로 저장하므로 NUL과 짝 없는
    서로게이트는 U+FFFD로 바꾼다.
    description은 og:description이다. 단서 추출에만 쓰고 DB와 캐시에 저장하지 않는다
    (NFR-007, D26). 로그에도 남지 않도록 repr에서 뺀다.
    """

    title: str | None
    description: str | None = field(default=None, repr=False)


class FetchFailure(StrEnum):
    """메타데이터를 얻지 못한 이유."""

    # http/https가 아니거나 공인 주소가 아니거나 조회하지 않는 호스트(인스타그램, D51)인 링크
    BLOCKED = "BLOCKED"
    UNSUPPORTED = "UNSUPPORTED"  # HTML이 아닌 응답
    HTTP_ERROR = "HTTP_ERROR"  # 2xx가 아닌 응답
    NETWORK = "NETWORK"  # DNS 해석·연결 실패, HTTP 프로토콜 오류
    REDIRECT_LIMIT = "REDIRECT_LIMIT"
    RESPONSE_TOO_LARGE = "RESPONSE_TOO_LARGE"
    TIMEOUT = "TIMEOUT"


class LinkFetchError(Exception):
    """링크의 메타데이터를 얻지 못했다. 메시지에는 링크 원문을 넣지 않는다(설계서 16.1 로그)."""

    def __init__(self, reason: FetchFailure) -> None:
        super().__init__(reason.value)
        self.reason = reason


class LinkMetadataFetcher(Protocol):
    """링크 메타데이터 조회 인터페이스(설계서 11.1)."""

    def fetch(self, url: str) -> LinkMetadata: ...


class FakeLinkMetadataFetcher:
    """외부 요청 없이 메타데이터가 없는 상태를 돌려준다."""

    def fetch(self, url: str) -> LinkMetadata:
        return LinkMetadata(title=None)


def build_link_metadata_fetcher() -> LinkMetadataFetcher:
    """LINK_FETCHER=http일 때만 실제 링크 조회를 사용한다."""
    if get_settings().link_fetcher == "http":
        return SafeLinkFetcher()
    return FakeLinkMetadataFetcher()


def resolve_host(host: str, port: int) -> list[str]:
    """시스템 DNS 해석기로 호스트 이름의 IP 주소를 모두 찾는다."""
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


@dataclass(frozen=True)
class _Page:
    body: bytes
    content_type: str | None


class SafeLinkFetcher:
    """링크를 GET으로 조회해 공개 메타데이터를 읽는다. 리다이렉트는 직접 따라가며 검사한다.

    resolver는 DNS 해석기, network_backend는 연결을 여는 httpcore2 네트워크 백엔드다.
    테스트는 둘 다 가짜를 넣어 실제 네트워크를 쓰지 않는다.
    """

    def __init__(
        self,
        resolver: Resolver = resolve_host,
        network_backend: httpcore2.NetworkBackend | None = None,
    ) -> None:
        self._resolver = resolver
        self._network = network_backend or httpcore2.SyncBackend()
        self._ssl_context = httpcore2.default_ssl_context()

    def fetch(self, url: str) -> LinkMetadata:
        """링크의 메타데이터를 읽는다. 얻지 못하면 LinkFetchError다."""
        deadline = monotonic() + _FETCH_TIMEOUT
        if not _FETCH_SLOTS.acquire(blocking=False):
            raise LinkFetchError(FetchFailure.NETWORK)
        try:
            future = _FETCH_POOL.submit(self._fetch, url, deadline)
        except RuntimeError:
            _FETCH_SLOTS.release()
            raise
        future.add_done_callback(lambda _: _FETCH_SLOTS.release())
        try:
            return future.result(timeout=_remaining(deadline))
        except TimeoutError:
            raise LinkFetchError(FetchFailure.TIMEOUT) from None

    def _fetch(self, url: str, deadline: float) -> LinkMetadata:
        target = _allowed_url(url)
        for redirect_count in range(_MAX_REDIRECTS + 1):
            result = self._get(target, deadline)
            _remaining(deadline)
            if isinstance(result, _Page):
                metadata = _parse_metadata(_decode_html(result.body, result.content_type))
                _remaining(deadline)
                return metadata
            if redirect_count == _MAX_REDIRECTS:
                break
            target = _redirect_target(target, result)
        raise LinkFetchError(FetchFailure.REDIRECT_LIMIT)

    def _get(self, url: httpx2.URL, deadline: float) -> _Page | str:
        """한 번 요청한다. HTML 본문 또는 리다이렉트의 Location을 돌려준다."""
        _remaining(deadline)
        network = _PinnedBackend(self._network, self._public_address(url), deadline)
        headers = [(b"Host", url.netloc), *_REQUEST_HEADERS]
        try:
            with (
                httpcore2.ConnectionPool(
                    ssl_context=self._ssl_context, network_backend=network
                ) as pool,
                pool.stream("GET", _core_url(url), headers=headers) as response,
            ):
                location = _header(response.headers, b"location")
                if response.status in _REDIRECT_STATUSES and location:
                    return location
                if not 200 <= response.status < 300:
                    raise LinkFetchError(FetchFailure.HTTP_ERROR)
                content_type = _header(response.headers, b"content-type")
                if not _is_html(content_type):
                    raise LinkFetchError(FetchFailure.UNSUPPORTED)
                return _Page(_read_body(response), content_type)
        except httpcore2.TimeoutException:
            raise LinkFetchError(FetchFailure.TIMEOUT) from None
        except (httpcore2.NetworkError, httpcore2.ProtocolError):
            raise LinkFetchError(FetchFailure.NETWORK) from None

    def _public_address(self, url: httpx2.URL) -> str:
        """연결할 IP 주소다. 링크에 쓴 IP나 DNS 해석 결과 중 하나라도 공인 주소가 아니면
        BLOCKED다."""
        host = url.raw_host.decode("ascii")
        addresses = _literal_address(host) or self._resolve(
            host, url.port or _ALLOWED_SCHEMES[url.scheme]
        )
        if not all(_is_public(address) for address in addresses):
            raise LinkFetchError(FetchFailure.BLOCKED)
        return str(addresses[0])

    def _resolve(self, host: str, port: int) -> list[IPv4Address | IPv6Address]:
        try:
            addresses = [ip_address(address) for address in self._resolver(host, port)]
        except (OSError, ValueError):
            raise LinkFetchError(FetchFailure.NETWORK) from None
        if not addresses:
            raise LinkFetchError(FetchFailure.NETWORK)
        return addresses


class _PinnedBackend(httpcore2.NetworkBackend):
    """요청한 호스트 이름 대신 검사를 마친 IP 주소로만 연결한다.

    연결 주소만 바꾸므로 Host 헤더와 TLS 인증서 확인(SNI)은 원래 호스트 이름으로 한다.
    """

    def __init__(self, network: httpcore2.NetworkBackend, address: str, deadline: float) -> None:
        self._network = network
        self._address = address
        self._deadline = deadline

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[httpcore2.SOCKET_OPTION] | None = None,
    ) -> httpcore2.NetworkStream:
        stream = self._network.connect_tcp(
            self._address, port, _remaining(self._deadline), local_address, socket_options
        )
        return _DeadlineStream(stream, self._deadline)


class _DeadlineStream(httpcore2.NetworkStream):
    """HTTP가 여러 번 읽더라도 같은 마감 시각을 적용한다."""

    def __init__(self, stream: httpcore2.NetworkStream, deadline: float) -> None:
        self._stream = stream
        self._deadline = deadline

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        return self._stream.read(max_bytes, _remaining(self._deadline))

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        self._stream.write(buffer, _remaining(self._deadline))

    def close(self) -> None:
        self._stream.close()

    def start_tls(
        self,
        ssl_context: ssl.SSLContext,
        server_hostname: str | None = None,
        timeout: float | None = None,
    ) -> httpcore2.NetworkStream:
        stream = self._stream.start_tls(ssl_context, server_hostname, _remaining(self._deadline))
        return _DeadlineStream(stream, self._deadline)

    def get_extra_info(self, info: str) -> Any:
        return self._stream.get_extra_info(info)


def _remaining(deadline: float) -> float:
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise LinkFetchError(FetchFailure.TIMEOUT)
    return remaining


def _read_body(response: httpcore2.Response) -> bytes:
    # 압축을 풀지 않는다. 압축된 본문을 1MB 제한으로 검사해도 풀었을 때 크기는 알 수 없다.
    if any(
        name.lower() == b"content-encoding" and value.strip().lower() != b"identity"
        for name, value in response.headers
    ):
        raise LinkFetchError(FetchFailure.UNSUPPORTED)
    content_length = _header(response.headers, b"content-length")
    try:
        declared_size = int(content_length) if content_length is not None else 0
    except ValueError:
        raise LinkFetchError(FetchFailure.NETWORK) from None
    if declared_size > _MAX_BODY_BYTES:
        raise LinkFetchError(FetchFailure.RESPONSE_TOO_LARGE)
    body = bytearray()
    for chunk in response.iter_stream():
        if len(body) + len(chunk) > _MAX_BODY_BYTES:
            raise LinkFetchError(FetchFailure.RESPONSE_TOO_LARGE)
        body.extend(chunk)
    return bytes(body)


def _allowed_url(url: str | httpx2.URL) -> httpx2.URL:
    """호스트가 있는 http/https 주소만 받는다. 그 밖에는 BLOCKED다.

    인스타그램은 이용약관이 허가 없는 자동 수집을 금지하고 robots.txt가 전부 막으므로 조회하지
    않는다(D51).
    """
    try:
        parsed = httpx2.URL(url)
    except httpx2.InvalidURL:
        raise LinkFetchError(FetchFailure.BLOCKED) from None
    if (
        parsed.scheme not in _ALLOWED_SCHEMES
        or not parsed.raw_host
        or parsed.userinfo
        or (parsed.port is not None and not 1 <= parsed.port <= 65535)
        or detect_source_type(str(parsed)) == SourceType.INSTAGRAM
    ):
        raise LinkFetchError(FetchFailure.BLOCKED)
    return parsed


def _redirect_target(url: httpx2.URL, location: str) -> httpx2.URL:
    """리다이렉트할 주소다. 상대 주소는 지금 주소를 기준으로 푼다."""
    try:
        target = url.join(location)
    except httpx2.InvalidURL:
        raise LinkFetchError(FetchFailure.BLOCKED) from None
    return _allowed_url(target)


def _literal_address(host: str) -> list[IPv4Address | IPv6Address]:
    """링크에 IP 주소를 직접 썼으면 그 주소다. DNS로 해석하지 않는다."""
    try:
        return [ip_address(host)]
    except ValueError:
        return []


def _is_public(address: IPv4Address | IPv6Address) -> bool:
    """공인 유니캐스트 주소인지 본다.

    IANA 특수 목적 대역(is_global이 아닌 주소: 루프백, 사설망, 링크 로컬, IPv6 고유 로컬 등)과
    멀티캐스트, 예약 대역(NAT64 포함), 폐기된 IPv6 사이트 로컬을 막는다. IPv4 매핑 IPv6 주소
    (::ffff:0:0/96)는 OWASP SSRF 문서의 최소 차단 목록대로 안의 IPv4와 관계없이 막는다.
    """
    if isinstance(address, IPv6Address) and (
        address.is_site_local or address.ipv4_mapped is not None
    ):
        return False
    return address.is_global and not (address.is_multicast or address.is_reserved)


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

    BOM, HTTP 헤더의 charset, 본문 앞 meta의 선언 순서로 인코딩을 정한다(HTML Standard의 인코딩
    판단 순서). 선언이 없거나 쓸 수 없으면 UTF-8로 읽고, UTF-8이 아니면 한국어 페이지로 보고
    CP949로 읽는다.
    """
    for mark, encoding in _BYTE_ORDER_MARKS:
        if body.startswith(mark):
            return body[len(mark) :].decode(encoding, errors="replace")
    text = _decode_with(body, _charset_param(content_type))
    if text is not None:
        return text
    for charset in _prescan_charsets(body[:_PRESCAN_BYTES]):
        text = _decode_with(body, charset, from_meta=True)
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


def _prescan_charsets(head: bytes) -> Iterator[str]:
    """본문 앞부분에서 meta의 인코딩 선언을 순서대로 찾는다(HTML Standard의 사전 검사).

    주석은 건너뛰고 태그는 속성 단위로 읽으므로, 주석이나 다른 속성 값에 든 'charset'은 선언으로
    보지 않는다. 태그가 끝나기 전에 바이트가 끝나면 선언이 없는 것으로 본다.
    """
    position = 0
    while (position := head.find(b"<", position)) >= 0:
        if head.startswith(b"<!--", position):
            end = head.find(b"-->", position + 2)
            if end < 0:
                return
            position = end + 3
        elif tag := _PRESCAN_TAG.match(head, position):
            read = _prescan_attributes(head, tag.end())
            if read is None:
                return
            attributes, position = read
            if tag.group(1) and (charset := _meta_charset(attributes)):
                yield charset
        elif head.startswith((b"<!", b"</", b"<?"), position):
            end = head.find(b">", position)
            if end < 0:
                return
            position = end + 1
        else:
            position += 1


def _prescan_attributes(head: bytes, position: int) -> tuple[dict[bytes, bytes], int] | None:
    """태그의 속성을 '>'까지 읽고, '>' 다음 위치를 함께 돌려준다.

    이름과 값은 소문자로 바꾸고, 같은 이름이 또 오면 처음 값을 쓴다. 태그가 끝나기 전에 바이트가
    끝나면 None이다.
    """
    attributes: dict[bytes, bytes] = {}
    while attribute := _PRESCAN_ATTRIBUTE.match(head, position):
        position = attribute.end()
        if head.startswith(b"=", position):  # 따옴표가 닫히기 전에 바이트가 끝났다
            return None
        name, value = attribute.groups(b"")
        if value[:1] in (b'"', b"'"):
            value = value[1:-1]
        attributes.setdefault(name.lower(), value.lower())
    end = _PRESCAN_TAG_END.match(head, position)
    return (attributes, end.end()) if end else None


def _meta_charset(attributes: dict[bytes, bytes]) -> str | None:
    """meta 태그 하나의 인코딩 선언이다.

    charset 속성, 또는 http-equiv가 content-type인 meta의 content 속성 안 charset만 선언이다.
    """
    if b"charset" in attributes:
        label = attributes[b"charset"]
    elif attributes.get(b"http-equiv") == b"content-type":
        label = _content_charset(attributes.get(b"content", b""))
    else:
        return None
    return label.strip(b"\t\n\f\r ").decode("latin-1") or None


def _content_charset(content: bytes) -> bytes:
    """content 속성 값(예: text/html; charset=euc-kr)에서 charset 값을 꺼낸다. 없으면 빈 값이다."""
    match = _CONTENT_CHARSET.search(content)
    if match is None:
        return b""
    value = content[match.end() :]
    if value[:1] in (b'"', b"'"):
        label, closed, _ = value[1:].partition(value[:1])
        return label if closed else b""
    return re.split(rb"[\t\n\f\r ;]", value, maxsplit=1)[0]


def _decode_with(body: bytes, charset: str | None, *, from_meta: bool = False) -> str | None:
    """선언된 charset으로 읽는다. 모르거나 글자 인코딩이 아닌 이름이면 None이다.

    WHATWG Encoding Standard처럼 EUC-KR은 그 확장인 CP949로 읽는다. HTML의 meta 선언에
    있는 UTF-16 계열은 UTF-8로, x-user-defined는 Windows-1252로 읽는다.
    """
    if not charset:
        return None
    if from_meta and charset == "x-user-defined":
        charset = "windows-1252"
    try:
        codec = codecs.lookup(charset).name
        if from_meta and codec in {"utf-16", "utf-16-le", "utf-16-be"}:
            codec = "utf-8"
        return body.decode("cp949" if codec == "euc_kr" else codec, errors="replace")
    except (LookupError, ValueError):  # 이름에 NUL이 있으면 ValueError다. UnicodeError도 포함한다
        return None


def _parse_metadata(html: str) -> LinkMetadata:
    parser = _MetaParser()
    parser.feed(html)
    parser.close()
    title = parser.og_title or parser.title
    return LinkMetadata(
        title=_storable_title(title) if title else None,
        description=parser.og_description,
    )


def _storable_title(title: str) -> str:
    """Share.meta_title에 저장할 수 있는 제목이다.

    NUL과 짝 없는 서로게이트를 U+FFFD로 바꾸고 200자까지 자른다. HTML 파서도 제목과 속성 값의
    NUL을 U+FFFD로 바꾼다.
    """
    return _UNSTORABLE_CHARACTERS.sub("�", title)[:MAX_TITLE_LENGTH].rstrip()


class _MetaParser(HTMLParser):
    """문서의 og:title, og:description, title을 모은다. SVG·MathML·template의 내용은 건너뛴다."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.og_title: str | None = None
        self.og_description: str | None = None
        self.title: str | None = None
        self._title_parts: list[str] | None = None
        self._excluded_elements: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._title_parts is not None:
            return
        if tag in _NON_DOCUMENT_CONTAINERS:
            self._excluded_elements.append(tag)
        elif self._excluded_elements:
            return
        elif tag == "meta":
            self._read_meta(dict(attrs))
        elif tag == "title" and self.title is None:
            self._title_parts = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag not in _NON_DOCUMENT_CONTAINERS:
            super().handle_startendtag(tag, attrs)

    def handle_data(self, data: str) -> None:
        if self._title_parts is not None:
            self._title_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if self._excluded_elements:
            if tag == self._excluded_elements[-1]:
                self._excluded_elements.pop()
        elif tag == "title" and self._title_parts is not None:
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
