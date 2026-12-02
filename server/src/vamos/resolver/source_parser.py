"""공유 텍스트의 링크를 찾고, 출처를 판별하고, 정규화한다(R-01).

DB와 API 없이 쓰는 순수 모듈이다. 공유 항목 저장(S-05)과 해석(S-06)이 가져다 쓴다.
"""

import re
from enum import StrEnum
from urllib.parse import SplitResult, urlsplit


class SourceType(StrEnum):
    """링크로 판별한 출처. 값은 api.md의 SourceType을 따른다."""

    INSTAGRAM = "INSTAGRAM"
    NAVER_BLOG = "NAVER_BLOG"
    NAVER_MAP = "NAVER_MAP"
    KAKAO_MAP = "KAKAO_MAP"
    OTHER = "OTHER"


# http/https로 시작해 공백 전까지를 링크 후보로 본다. <, >, "는 링크에 쓸 수 없어 끝으로 본다.
_LINK_CANDIDATE = re.compile(r"https?://[^\s<>\"]+", re.IGNORECASE)
# GFM 자동 링크 확장처럼 후보 끝의 문장 부호와 짝이 없는 닫는 괄호는 링크로 보지 않는다.
_TRAILING_PUNCTUATION = ".,:;!?'"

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

# 링크가 가리키는 대상과 관계없는 추적 파라미터. utm_*는 접두사로 찾는다.
_TRACKING_PARAMS = frozenset({"igsh", "igshid", "fbclid", "gclid"})
_TRACKING_PARAM_PREFIX = "utm_"
_DEFAULT_PORTS = {"http": 80, "https": 443}


def find_first_url(text: str) -> str | None:
    """공유 텍스트에서 첫 http/https 링크를 찾는다. 없으면 None이다."""
    match = _LINK_CANDIDATE.search(text)
    if match is None:
        return None
    return _strip_trailing_punctuation(match.group())


def _strip_trailing_punctuation(link: str) -> str:
    """링크 끝의 문장 부호와 짝이 없는 닫는 괄호를 뺀다."""
    while link[-1] in _TRAILING_PUNCTUATION or _ends_with_unmatched_paren(link):
        link = link[:-1]
    return link


def _ends_with_unmatched_paren(link: str) -> bool:
    return link.endswith(")") and link.count(")") > link.count("(")


def detect_source_type(url: str) -> SourceType:
    """링크의 호스트로 출처를 판별한다. 표에 없는 호스트는 OTHER다."""
    host = urlsplit(url).hostname or ""
    for domain, source_type in _SOURCE_HOSTS.items():
        if host == domain or host.endswith(f".{domain}"):
            return source_type
    return SourceType.OTHER


def normalize_url(url: str) -> str:
    """캐시 키와 중복 판별에 쓸 정규화 링크를 만든다(설계서 13.2 normalized_url).

    다른 링크를 같은 링크로 합치지 않도록 같은 링크가 확실한 변환만 한다. 스킴과 호스트를
    소문자로 바꾸고, 기본 포트와 추적 파라미터를 지우고, 빈 경로는 /로 쓴다. 경로, 남은
    파라미터의 순서와 인코딩, 프래그먼트는 그대로 둔다.
    """
    parts = urlsplit(url)
    normalized = f"{parts.scheme}://{_normalize_netloc(parts)}{parts.path or '/'}"
    query = _remove_tracking_params(parts.query)
    if query:
        normalized += f"?{query}"
    if parts.fragment:
        normalized += f"#{parts.fragment}"
    return normalized


def _normalize_netloc(parts: SplitResult) -> str:
    """호스트를 소문자로 바꾸고 기본 포트를 지운다. 사용자 정보는 그대로 둔다."""
    userinfo, at, host_port = parts.netloc.rpartition("@")
    host_port = host_port.lower()
    default_port = _DEFAULT_PORTS[parts.scheme]
    if parts.port == default_port:
        host_port = host_port.removesuffix(f":{default_port}")
    return f"{userinfo}{at}{host_port}"


def _remove_tracking_params(query: str) -> str:
    """쿼리에서 추적 파라미터만 지운다. 남은 파라미터는 원래 문자열 그대로 잇는다."""
    kept = [param for param in query.split("&") if not _is_tracking_param(param)]
    return "&".join(kept)


def _is_tracking_param(param: str) -> bool:
    name = param.split("=", 1)[0]
    return name in _TRACKING_PARAMS or name.startswith(_TRACKING_PARAM_PREFIX)
