"""공유 텍스트의 링크를 찾고, 출처를 판별하고, 정규화한다(R-01).

DB와 API 없이 쓰는 순수 모듈이다. 공유 항목 저장(S-05)은 요청의 url을 validate_url로
검사하고, url이 없으면 find_first_url로 공유 텍스트의 첫 링크를 찾는다. 그 링크로
detect_source_type과 normalize_url을 부른다.
"""

import re
from enum import StrEnum
from ipaddress import IPv6Address
from urllib.parse import SplitResult, urlsplit

MAX_URL_LENGTH = 2048


class SourceType(StrEnum):
    """링크로 판별한 출처. 값은 api.md의 SourceType을 따른다."""

    INSTAGRAM = "INSTAGRAM"
    NAVER_BLOG = "NAVER_BLOG"
    NAVER_MAP = "NAVER_MAP"
    KAKAO_MAP = "KAKAO_MAP"
    OTHER = "OTHER"


class InvalidUrlError(Exception):
    """링크가 http/https 절대 주소가 아니거나 2048자를 넘는다(api.md의 INVALID_URL).

    Pydantic 검증기 안에서 던져도 422 INVALID_INPUT으로 바뀌지 않도록 ValueError를 상속하지
    않는다. 메시지에는 링크 원문을 넣지 않는다(설계서 16.1 로그). 사용자 정보(user:pass@)가
    있는 링크도 이 오류다(RFC 9110 4.2.4).
    """

    def __init__(self) -> None:
        super().__init__("링크는 http/https 절대 주소이고 2048자 이하여야 한다")


# 스킴(RFC 3986 3.1)의 첫 글자부터 공백 전까지를 링크 후보로 본다. 스킴을 처음부터 읽어야
# web+https://의 https://를 링크로 잘못 읽지 않는다. http/https인지는 _is_valid_url이 본다.
# <, >, "는 링크에 쓸 수 없어 끝으로 본다.
_LINK_CANDIDATE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s<>\"]+")
# GFM 자동 링크 확장처럼 후보 끝의 문장 부호와 짝이 없는 닫는 괄호는 링크로 보지 않는다.
_TRAILING_PUNCTUATION = ".,:;!?'"
# 공백과 제어 문자는 링크에 들어갈 수 없다.
_SPACE_OR_CONTROL = re.compile(r"[\s\x00-\x1f\x7f]")
# RFC 3986 3.2.2 host와 3.2.3 port. 대괄호 안은 IPv6 주소이고, 값은 urlsplit이 검사한다.
_IPV6_LITERAL = r"\[[0-9A-Fa-f:.]+\]"
# 이름(IPv4 포함)은 unreserved, sub-delims, 퍼센트 인코딩으로 쓴다. 한글 도메인처럼 ASCII 밖의
# 문자는 한글 경로와 같이 받는다(RFC 3987).
_REG_NAME = r"(?:[A-Za-z0-9\-._~!$&'()*+,;=]|%[0-9A-Fa-f]{2}|[^\x00-\x7f])+"
_HOST_AND_PORT = re.compile(rf"(?:{_IPV6_LITERAL}|{_REG_NAME})(?::[0-9]*)?")

# 출처별 호스트. 이 호스트이거나 그 하위 도메인이면 그 출처다.
# 단축 링크 naver.me와 kko.to는 지도 앱 공유로 본다(설계서 10.2).
_SOURCE_HOSTS = {
    "instagram.com": SourceType.INSTAGRAM,
    "blog.naver.com": SourceType.NAVER_BLOG,
    "naver.me": SourceType.NAVER_MAP,
    "map.naver.com": SourceType.NAVER_MAP,
    "place.naver.com": SourceType.NAVER_MAP,
    "kko.to": SourceType.KAKAO_MAP,
    "map.kakao.com": SourceType.KAKAO_MAP,
}

# 링크 메타데이터를 조회하지 않는 출처. 약관이 허가 없는 자동 수집을 금지·제한한다(D51).
# 이 출처의 링크는 공유 텍스트에서만 단서를 찾는다. 오너가 바꿀 수 있는 기본값이다.
NO_METADATA_FETCH_SOURCES: frozenset[str] = frozenset({SourceType.INSTAGRAM, SourceType.NAVER_BLOG})

# 링크가 가리키는 대상과 관계없는 추적 파라미터. utm_*는 접두사로 찾는다.
_TRACKING_PARAMS = frozenset({"igsh", "igshid", "fbclid", "gclid"})
_TRACKING_PARAM_PREFIX = "utm_"
_DEFAULT_PORTS = {"http": 80, "https": 443}


def validate_url(url: str) -> str:
    """요청의 링크를 검사하고 앞뒤 공백을 지워 돌려준다. 어기면 InvalidUrlError다."""
    link = url.strip()
    if not _is_valid_url(link):
        raise InvalidUrlError()
    return link


def find_first_url(text: str) -> str | None:
    """공유 텍스트에서 첫 http/https 링크를 찾는다. 없으면 None이다.

    2048자를 넘거나 호스트가 없는 등 validate_url 규칙에 맞지 않는 후보는 건너뛴다.
    """
    for match in _LINK_CANDIDATE.finditer(text):
        link = _strip_trailing_punctuation(match.group())
        if _is_valid_url(link):
            return link
    return None


def _strip_trailing_punctuation(link: str) -> str:
    """링크 끝의 문장 부호와 짝이 없는 닫는 괄호를 뺀다."""
    while link[-1] in _TRAILING_PUNCTUATION or _ends_with_unmatched_paren(link):
        link = link[:-1]
    return link


def _ends_with_unmatched_paren(link: str) -> bool:
    return link.endswith(")") and link.count(")") > link.count("(")


def _is_valid_url(link: str) -> bool:
    """공백·제어 문자가 없고 2048자 이하인 http/https 절대 주소인지 본다.

    호스트는 RFC 3986 문법을 따라야 하고, 사용자 정보(user:pass@)는 받지 않는다.
    """
    if len(link) > MAX_URL_LENGTH or _SPACE_OR_CONTROL.search(link):
        return False
    try:
        parts = urlsplit(link)  # IPv6 주소의 대괄호가 닫히지 않으면 ValueError다.
        port = parts.port  # 포트가 숫자가 아니거나 범위를 벗어나면 ValueError다.
        if parts.netloc.startswith("["):
            IPv6Address(parts.hostname or "")
    except ValueError:
        return False
    return (
        parts.scheme in _DEFAULT_PORTS
        and (port is None or 1 <= port <= 65535)
        and "@" not in parts.netloc  # 사용자 정보는 오류로 다룬다(RFC 9110 4.2.4).
        and _HOST_AND_PORT.fullmatch(parts.netloc) is not None
    )


def detect_source_type(url: str) -> SourceType:
    """링크의 호스트로 출처를 판별한다. 표에 없는 호스트는 OTHER다.

    링크는 validate_url이나 find_first_url을 거친 값이다.
    """
    # 호스트 끝의 점 하나는 DNS 루트라서 같은 이름이다. 정규화 링크에는 남기고 여기서만 뗀다(D28).
    host = (urlsplit(url).hostname or "").removesuffix(".")
    for domain, source_type in _SOURCE_HOSTS.items():
        if host == domain or host.endswith(f".{domain}"):
            return source_type
    return SourceType.OTHER


def normalize_url(url: str) -> str:
    """캐시 키와 중복 판별에 쓸 정규화 링크를 만든다(설계서 13.2 normalized_url).

    다른 링크를 같은 링크로 합치지 않도록 같은 링크가 확실한 변환만 한다. 스킴과 호스트를
    소문자로 바꾸고, 기본 포트와 추적 파라미터를 지우고, 빈 경로는 /로 쓴다. 경로, 남은
    파라미터의 순서와 인코딩, 프래그먼트는 그대로 둔다. 링크는 validate_url이나
    find_first_url을 거친 값이다.
    """
    parts = urlsplit(url)
    normalized = f"{parts.scheme}://{_normalize_netloc(parts)}{parts.path or '/'}"
    query = _remove_tracking_params(parts.query)
    if query:
        normalized += f"?{query}"
    if "#" in url:  # 빈 프래그먼트도 #를 남긴다(RFC 3986 6.2.3).
        normalized += f"#{parts.fragment}"
    return normalized


def _normalize_netloc(parts: SplitResult) -> str:
    """호스트를 소문자로 바꾸고 기본 포트와 빈 포트 구분자를 지운다.

    포트는 숫자로 비교하므로 :0443처럼 앞에 0이 붙어도 지운다. 포트는 마지막 : 뒤에 있다.
    """
    netloc = parts.netloc.lower()
    if netloc.endswith(":") or parts.port == _DEFAULT_PORTS[parts.scheme]:
        netloc = netloc[: netloc.rindex(":")]
    return netloc


def _remove_tracking_params(query: str) -> str:
    """쿼리에서 추적 파라미터만 지운다. 남은 파라미터는 원래 문자열 그대로 잇는다."""
    kept = [param for param in query.split("&") if not _is_tracking_param(param)]
    return "&".join(kept)


def _is_tracking_param(param: str) -> bool:
    name = param.split("=", 1)[0]
    return name in _TRACKING_PARAMS or name.startswith(_TRACKING_PARAM_PREFIX)
