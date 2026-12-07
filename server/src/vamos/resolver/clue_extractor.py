"""공유 텍스트와 링크 메타데이터에서 장소 단서를 규칙으로 뽑는다(R-03).

DB와 API 없이 쓰는 순수 모듈이다. 기본 해석(S-06)은 지도 공유 텍스트를 extract_map_share로
먼저 읽는다. 공유 텍스트, 링크 제목, 링크 설명의 일반 단서는 extract_clues에서 얻는다.
규칙과 범위는 decisions.md D34에 있다.
"""

import re
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from itertools import pairwise

from vamos.resolver.source_parser import SourceType, detect_source_type, find_first_url

MAX_CLUES = 5


@dataclass(frozen=True)
class Clue:
    """장소 단서. 필드는 api.md 6.8 Clue와 같고, 지점과 지역은 없으면 None이다."""

    name: str
    branch: str | None = None
    region: str | None = None


@dataclass(frozen=True)
class ClueCandidates:
    """입력에서 추출한 규칙별 단서와 첫 지역명."""

    by_rule: tuple[tuple[Clue, ...], ...]
    region: str | None


@dataclass(frozen=True)
class MapShare:
    """지도 공유 텍스트에서 얻은 장소명과 검색에 쓸 주소."""

    name: str
    address: str | None = None


_MAP_SHARE_HEADERS = {
    SourceType.KAKAO_MAP: "[카카오맵]",
    SourceType.NAVER_MAP: "[네이버 지도]",
}
_ADDRESS_LABEL = re.compile(r"^주소\s*[:：]\s*")
# 도로명이나 지번 주소의 끝에는 도로·법정동 이름과 건물 번호 또는 지번이 온다.
_ADDRESS_NUMBER = re.compile(
    r"[가-힣\d·.]+(?:(?:로|길)\s+(?:지하\s*)?|(?:동|리|가|읍|면)\s+(?:산\s*)?)\d+(?=\b|[-(])"
)


# 지역명과 단서에 넣을 이름. 17개 시·도의 짧은 이름, 짧은 이름으로 시작하지 않는 도의
# 정식 이름, 여행지로 많이 찾는 시·군이다.
_PROVINCES = {
    **{
        name: name
        for name in (
            "서울", "부산", "대구", "인천", "광주", "대전", "울산", "세종", "경기",
            "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주",
        )
    },
    "충청북도": "충북",
    "충청남도": "충남",
    "전라북도": "전북",
    "전라남도": "전남",
    "경상북도": "경북",
    "경상남도": "경남",
}  # fmt: skip
_CITIES = (
    "강릉", "속초", "춘천", "평창", "양양", "가평", "수원", "단양", "경주", "포항",
    "안동", "전주", "군산", "여수", "순천", "목포", "통영", "거제", "남해", "서귀포",
)  # fmt: skip
_REGIONS = _PROVINCES | {name: name for name in _CITIES}

# 핀 문구에서는 행정 구역부터 번지까지 주소 형식으로 이어질 때만 상호 후보에서 뺀다.
_PIN_ADDRESS = re.compile(
    rf"(?:(?>[가-힣\d·.]+(?:시|도|군|구|읍|면|동|리)\s+|(?:{'|'.join(_REGIONS)})\s+))*"
    rf"{_ADDRESS_NUMBER.pattern}(?:-\d+)?(?:\s+(?:지하\s*)?\d+(?:동|층|호))*"
)

# 지역명 뒤에 붙는 행정 구역 이름과 조사. 부산광역시, 제주도에서처럼 붙어도 지역명이다.
_ADMIN_SUFFIXES = (
    "", "시", "도", "군", "구", "읍", "면", "동", "광역시", "특별시", "특별자치시", "특별자치도",
)  # fmt: skip
_PARTICLES = (
    "", "에서", "으로", "까지", "부터", "에", "의", "은", "는", "이", "가", "을", "를", "도", "로",
)  # fmt: skip
# 상호가 아닌 범주·감상 낱말. 해시태그가 이 말로 끝나면 상호로 보지 않는다.
_GENERIC_WORDS = (
    "맛집", "카페", "여행", "핫플", "핫플레이스", "데이트", "가볼만한곳", "나들이", "투어",
    "추천", "후기", "일상", "데일리", "스타그램", "그램", "맞팔", "소통", "오션뷰", "야경",
)  # fmt: skip
# 지역명 바로 뒤에 이 말이 오면 그 낱말을 지역명으로 본다. #부산맛집도 지역명 부산이다.
_REGION_TAILS = frozenset(
    {suffix + particle for suffix in _ADMIN_SUFFIXES for particle in _PARTICLES}
    | set(_GENERIC_WORDS)
)
# 상호 끝에 흔히 붙는 업종어. 앱 범주(설계서 13.3)의 맛집·카페·숙소·문화·관광에서 골랐다.
# 카페는 #부산카페처럼 분류어로 더 많이 쓰여 넣지 않는다.
_SHOP_TYPES = (
    "커피", "베이커리", "제과", "빵집", "식당", "분식", "국밥", "횟집", "포차",
    "호텔", "펜션", "리조트", "게스트하우스", "박물관", "미술관", "해수욕장",
)  # fmt: skip
# 이름 + 업종어 + 조사. '파도커피를'에서 상호는 파도커피, 이름은 파도다.
_SHOP_NAME = re.compile(
    rf"((.+)(?:{'|'.join(_SHOP_TYPES)}))(?:{'|'.join(filter(None, _PARTICLES))})?"
)

_PIN = re.compile("📍\ufe0f?")
# 📍 뒤의 '항목: 값'. 상호를 적는 항목만 단서로 쓰고 주소·영업시간 같은 항목은 버린다.
_LABELED = re.compile(r"\s*([가-힣]{1,5})\s*[:：]\s*(.*)")
_NAME_LABELS = frozenset(
    {"상호", "상호명", "가게", "가게명", "매장", "매장명", "장소", "장소명", "이름"}
)
_EMOJI = "\U0001f000-\U0001faff\U00002600-\U000027bf\U00002b00-\U00002bff\U0000fe0f\U0000200d"
_EMOJI_CHAR = re.compile(f"[{_EMOJI}]")
_QUOTES = "\"'“”‘’「」『』"
_WORD_EDGES = _QUOTES + "()[]{}<>.,!?~…:;#@"
# 큰따옴표, 둥근 따옴표, 낫표 안의 문구. 작은따옴표는 Mom's처럼 영문자에 붙은 것을 뺀다.
_QUOTED = re.compile(
    r'"[^"\n]+"|“[^”\n]+”|‘[^’\n]+’|「[^」\n]+」|『[^』\n]+』'
    r"|(?<![A-Za-z])'[^'\n]+'(?![A-Za-z])"
)
# 핀 구분 기호는 짝이 맞는 따옴표 밖에서 적용한다.
_PIN_SEPARATOR = re.compile(
    rf"{_QUOTED.pattern}|(?P<separator>[()\[\]{{}}<>|/,·•#@~!?…:;{_EMOJI}]|\.(?:\s|$)|\s-\s)"
)
# 따옴표 안에서는 괄호 주석 앞까지만 상호로 읽는다.
_QUOTE_ANNOTATION = re.compile(r"[()\[\]{}<>]")
# 지점 규칙에서 따옴표 문구는 한 낱말이다. 영문자 뒤의 아포스트로피는 단어에 남긴다.
_TOKEN = re.compile(rf"(?P<quote>{_QUOTED.pattern})|(?:[^\s\"“‘「『']|(?<=[A-Za-z])')+|\S")
# 점수(4.5점)와, '점'으로 끝나지만 지점이 아닌 말.
_SCORE = re.compile(r"[\d.,/]+점")
_NOT_BRANCH_ENDINGS = (
    "평점", "만점", "총점", "장점", "단점", "시점", "관점", "초점", "음식점", "편의점", "백화점",
)  # fmt: skip
_HASHTAG = re.compile(r"#(\w+)")
_HANGUL = re.compile(r"[가-힣]")
_WORD = re.compile(r"[가-힣A-Za-z0-9]+")
_URL = re.compile(r'https?://[^\s<>"“”「」『』]+', re.IGNORECASE)


def extract_map_share(text: str) -> MapShare | None:
    """지도 앱의 장소명, 선택 주소, 마지막 링크 순으로 된 공유 텍스트를 읽는다."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) < 2:
        return None

    url = lines.pop()
    if find_first_url(url) != url:
        return None
    header = _MAP_SHARE_HEADERS.get(detect_source_type(url))
    if header is None:
        return None

    lines[0] = lines[0].removeprefix(header).strip()
    if not lines[0]:
        lines.pop(0)
    if len(lines) not in (1, 2):
        return None

    name = lines[0]
    if not any(char.isalnum() for char in name) or _is_address(name) or find_first_url(name):
        return None
    if len(lines) == 1:
        return MapShare(name)

    address = lines[1]
    if not _is_address(address) or find_first_url(address):
        return None
    address = _ADDRESS_LABEL.sub("", address)
    return MapShare(name, address) if address else None


def _is_address(line: str) -> bool:
    return bool(_ADDRESS_LABEL.match(line) or _ADDRESS_NUMBER.search(line))


def extract_clues(texts: Iterable[str]) -> list[Clue]:
    """텍스트들에서 장소 단서를 찾아 앞선 규칙 순서로 최대 MAX_CLUES개를 돌려준다.

    규칙 순서는 📍 뒤 문구, "상호 + ○○점", 따옴표 안 상호, 해시태그, 지역명 바로 뒤 상호다.
    같은 규칙 안에서는 텍스트 순서를 따른다. 지점이 하나면 앞선 단서에 채운다. 여러 지점이
    나오면 지점이 명시된 단서의 순서를 따른다. 지역은 처음 나온 지역명으로 통일한다.
    """
    return select_clues(collect_clues(texts))


def collect_clues(texts: Iterable[str]) -> ClueCandidates:
    """원문을 지운 뒤에도 다른 입력의 단서와 합칠 수 있게 규칙별로 추출한다."""
    all_texts = [_URL.sub(" ", text) for text in texts]
    rules = (_pin_clues, _branch_clues, _quote_clues, _hashtag_clues, _region_name_clues)
    by_rule = tuple(
        tuple(
            dict.fromkeys(
                clue for text in all_texts for clue in rule(text) if _has_place_name(clue.name)
            )
        )
        for rule in rules
    )
    return ClueCandidates(by_rule, _find_region(all_texts))


def select_clues(*sources: ClueCandidates) -> list[Clue]:
    """규칙과 입력 순서대로 단서를 합쳐 지점과 지역을 적용한다."""
    region = next((source.region for source in sources if source.region is not None), None)
    by_rule = zip(*(source.by_rule for source in sources), strict=True)
    candidates = [clue for rule in by_rule for group in rule for clue in group]
    branches: defaultdict[str, set[str]] = defaultdict(set)
    for clue in candidates:
        if clue.branch:
            branches[clue.name].add(clue.branch)

    clues: dict[Clue, None] = {}
    for clue in candidates:
        known_branches = branches[clue.name]
        if len(known_branches) > 1 and clue.branch is None:
            continue
        branch = next(iter(known_branches)) if len(known_branches) == 1 else clue.branch
        clues[replace(clue, branch=branch, region=region)] = None
        if len(clues) == MAX_CLUES:
            break
    return list(clues)


def _has_place_name(phrase: str) -> bool:
    for token in phrase.split():
        word = token.strip(_WORD_EDGES)
        if word in _GENERIC_WORDS or _match_region(word) is not None:
            continue
        if any(char.isalnum() for char in word):
            return True
    return False


def _pin_clues(text: str) -> list[Clue]:
    """📍 뒤 문구를 상호와 지점으로 본다. 문구는 그 줄에서 구분 기호 앞까지다."""
    phrases: list[str] = []
    for line in text.splitlines():
        for part in _PIN.split(line)[1:]:
            phrase = _unlabel(part).strip()
            address = _PIN_ADDRESS.match(phrase)
            if address and not _cut_phrase(phrase[address.end() :]).strip():
                continue
            prefix = _cut_phrase(phrase)
            phrases.append(_QUOTED.sub(lambda match: _quoted_name_phrase(match.group()), prefix))
    return _clues_of(phrases)


def _unlabel(phrase: str) -> str:
    """'상호: ○○커피'처럼 항목 이름이 붙은 문구는 값만 남긴다. 상호 항목이 아니면 빈 문구다."""
    labeled = _LABELED.match(phrase)
    if labeled is None:
        return phrase
    return labeled.group(2) if labeled.group(1) in _NAME_LABELS else ""


def _cut_phrase(phrase: str) -> str:
    for match in _PIN_SEPARATOR.finditer(phrase):
        if match.lastgroup == "separator":
            return phrase[: match.start()]
    return phrase


def _branch_clues(text: str) -> list[Clue]:
    """'○○커피 해운대점'처럼 '점'으로 끝나는 지점과 그 앞 낱말을 상호로 본다."""
    # 따옴표 안에 지점이 있으면 따옴표 규칙에서 전체 상호를 뽑는다.
    text = _QUOTED.sub(_skip_quoted_branch, text)
    clues: list[Clue] = []
    for line in text.splitlines():
        # 📍 뒤 문구는 위치 표시 규칙에서 전체 상호를 뽑는다.
        before_pin, *pinned = _PIN.split(line)
        values = map(_unlabel, pinned)
        phrases = [before_pin, *(value[len(_cut_phrase(value)) :] for value in values)]
        for phrase in phrases:
            clues.extend(_branch_pairs(phrase))
    return clues


def _skip_quoted_branch(match: re.Match[str]) -> str:
    clue = _to_clue(_quoted_name_phrase(match.group()))
    return "\n" if clue and clue.branch else match.group()


def _branch_pairs(phrase: str) -> Iterable[Clue]:
    for name_token, branch_token in pairwise(_TOKEN.finditer(phrase)):
        if branch_token.group("quote"):
            continue
        branch = _strip_particle(_clean_word(branch_token.group()))
        if not _is_branch(branch):
            continue
        if name_token.group("quote"):
            clue = _to_clue(_quoted_name_phrase(name_token.group()))
            name = clue.name if clue else ""
        else:
            name = _clean_word(name_token.group())
        if name:
            yield Clue(name, branch)


def _clean_word(word: str) -> str:
    """낱말에서 이모지를 지우고 앞뒤의 따옴표·괄호·문장 부호를 뗀다."""
    return _EMOJI_CHAR.sub("", word).strip(_WORD_EDGES)


def _strip_particle(word: str) -> str:
    """'해운대점에서'처럼 지점 뒤에 붙은 조사를 뗀다."""
    for particle in _PARTICLES:
        if particle and word.endswith("점" + particle):
            return word.removesuffix(particle)
    return word


def _is_branch(word: str) -> bool:
    return (
        len(word) >= 2
        and word.endswith("점")
        and not _SCORE.fullmatch(word)
        and not word.endswith(_NOT_BRANCH_ENDINGS)
    )


def _quote_clues(text: str) -> list[Clue]:
    """따옴표 안 문구를 상호와 지점으로 본다."""
    return _clues_of(_quoted_name_phrase(match.group()) for match in _QUOTED.finditer(text))


def _quoted_name_phrase(quoted: str) -> str:
    return _QUOTE_ANNOTATION.split(quoted[1:-1], maxsplit=1)[0]


def _hashtag_clues(text: str) -> list[Clue]:
    """한글이 든 해시태그를 상호로 본다. #맛집, #카페투어처럼 범주 낱말로 끝나면 뺀다."""
    tags = _HASHTAG.findall(text)
    return _clues_of(
        tag for tag in tags if _HANGUL.search(tag) and not tag.endswith(_GENERIC_WORDS)
    )


def _region_name_clues(text: str) -> list[Clue]:
    """'부산 파도커피'처럼 지역명 바로 뒤에 오는, 업종어로 끝나는 낱말을 상호로 본다."""
    clues: list[Clue] = []
    for line in text.splitlines():
        words = [_clean_word(word) for word in line.split()]
        for before, word in pairwise(words):
            shop = _SHOP_NAME.fullmatch(word)
            if shop and shop.group(2) not in _GENERIC_WORDS and _match_region(before):
                clues.append(Clue(shop.group(1)))
    return clues


def _clues_of(phrases: Iterable[str]) -> list[Clue]:
    return [clue for phrase in phrases if (clue := _to_clue(phrase)) is not None]


def _to_clue(phrase: str) -> Clue | None:
    """문구를 상호와 지점으로 나눈다. 앞에서 처음 나온 지점 낱말 앞이 상호이고 뒤는 버린다."""
    words = [stripped for word in phrase.split() if (stripped := word.strip(_QUOTES))]
    for index in range(1, len(words)):
        branch = _strip_particle(words[index])
        if _is_branch(branch):
            return Clue(" ".join(words[:index]), branch)
    return Clue(" ".join(words)) if words else None


def _find_region(texts: list[str]) -> str | None:
    """텍스트에서 처음 나온 지역명. 없으면 None이다."""
    for text in texts:
        for word in _WORD.findall(text):
            region = _match_region(word)
            if region is not None:
                return region
    return None


def _match_region(word: str) -> str | None:
    """지역명 뒤에 행정 구역, 조사, 분류어만 남으면 그 지역명이다."""
    for name, region in _REGIONS.items():
        if word.startswith(name) and word[len(name) :] in _REGION_TAILS:
            return region
    return None
