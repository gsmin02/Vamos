"""공유 텍스트의 링크를 찾고, 출처를 판별하고, 정규화한다(R-01).

DB와 API 없이 쓰는 순수 모듈이다. 공유 항목 저장(S-05)과 해석(S-06)이 가져다 쓴다.
"""

import re
from enum import StrEnum
from urllib.parse import urlsplit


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
