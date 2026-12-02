"""공유 텍스트의 링크를 찾고, 출처를 판별하고, 정규화한다(R-01).

DB와 API 없이 쓰는 순수 모듈이다. 공유 항목 저장(S-05)과 해석(S-06)이 가져다 쓴다.
"""

import re

# http/https로 시작해 공백 전까지를 링크 후보로 본다. <, >, "는 링크에 쓸 수 없어 끝으로 본다.
_LINK_CANDIDATE = re.compile(r"https?://[^\s<>\"]+", re.IGNORECASE)
# GFM 자동 링크 확장처럼 후보 끝의 문장 부호와 짝이 없는 닫는 괄호는 링크로 보지 않는다.
_TRAILING_PUNCTUATION = ".,:;!?'"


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
