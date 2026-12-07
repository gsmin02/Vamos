"""장소 확정과 중복 통합(api.md 7.15, D45), 후보 조회와 수정(api.md 7.16~7.18).

외부 호출(장소 검색) 중에는 DB 트랜잭션을 열어 두지 않는다. 권한과 상태를 먼저 읽고 트랜잭션을
끝낸 뒤 장소를 검색하고, 결과는 공유 항목 행을 잠근 뒤 저장한다(D43과 같은 절차).
"""

import sqlite3
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from time import sleep
from typing import Literal, cast, get_args
from uuid import UUID

import psycopg
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from vamos.adapters.kakao_local import KakaoLocalPlaceSearchProvider
from vamos.adapters.place_search import (
    Category,
    PlaceSearchError,
    PlaceSearchProvider,
    PlaceSuggestion,
    SearchRegion,
)
from vamos.core.errors import APIError, ErrorCode
from vamos.core.permissions import require_trip_member
from vamos.core.regions import REGIONS
from vamos.repositories import candidate_repo, share_repo
from vamos.repositories.models import (
    Candidate,
    CandidateStatus,
    Choice,
    HardReason,
    Place,
    Provider,
    SharedItem,
    ShareStatus,
    Trip,
    Vote,
)

_MAX_CATEGORIES = 3  # 범주는 1~3개다(설계서 13.2).
_CATEGORIES = frozenset(get_args(Category))
_MAX_SAVE_RETRIES = 3
_PG_UNIQUE_VIOLATION = "23505"


@dataclass(frozen=True)
class _UniqueKey:
    """병합 대상 유니크 제약. 마이그레이션의 제약 이름과 SQLite 오류 메시지의 충돌 열이다."""

    constraint: str
    columns: str


_PLACE_KEY = _UniqueKey(
    "uq_places_provider_provider_place_id", "places.provider, places.provider_place_id"
)
_CANDIDATE_KEY = _UniqueKey(
    "uq_candidates_trip_id_place_id", "candidates.trip_id, candidates.place_id"
)


@dataclass(frozen=True)
class ConfirmResult:
    candidate_id: UUID
    merged: bool  # 기존 후보에 출처를 더했으면 True(200), 새 후보면 False(201)
    source_count: int


def confirm_share(
    db: Session,
    share_id: UUID,
    user_id: UUID,
    *,
    provider: str,
    provider_place_id: str,
    query: str,
    categories: Sequence[object] | None,
    reason: str | None,
    place_search: PlaceSearchProvider,
) -> ConfirmResult:
    """검색어로 여행 지역을 다시 검색해 고른 장소를 찾고 후보를 만든다(D14).

    범주를 생략하거나 null로 보내면 고른 장소의 추천 범주(category_hint)다(api.md 7.15).
    검색 장애는 503 EXTERNAL_UNAVAILABLE, 결과에 고른 장소가 없으면 422 PLACE_NOT_FOUND이고
    두 경우 모두 공유 항목을 바꾸지 않는다. 검색 오류도 저장 단계에서 행을 잠가 멤버십과 상태를
    다시 본 뒤에 알린다. 검색 중에 바뀐 항목은 403·409가 먼저다(D45).
    """
    chosen = None if categories is None else _validate_categories(categories)
    region = _read_region(db, share_id, user_id)
    found: PlaceSuggestion | ErrorCode
    try:
        suggestions = place_search.search(query, region)
    except PlaceSearchError:
        found = ErrorCode.EXTERNAL_UNAVAILABLE
    else:
        found = next(
            (
                place
                for place in suggestions
                if (place.provider, place.provider_place_id) == (provider, provider_place_id)
            ),
            ErrorCode.PLACE_NOT_FOUND,
        )
    # Q-04에서 이용 권한을 확인하기 전에는 Kakao 응답으로 새 Place를 저장하지 않는다(D33, D45).
    may_add_place = not isinstance(place_search, KakaoLocalPlaceSearchProvider)
    return _save(db, share_id, user_id, found, chosen, reason, may_add_place)


def _validate_categories(categories: Sequence[object]) -> list[Category]:
    """중복 없는 1~3개의 허용값이면 앞뒤 공백을 지운 범주를 보낸 순서대로 돌려준다.

    그 밖에는 422 INVALID_CATEGORY다(api.md 7.15, TC-08).
    """
    values = [value.strip() if isinstance(value, str) else value for value in categories]
    allowed = [value for value in values if isinstance(value, str) and value in _CATEGORIES]
    if (
        not 1 <= len(values) <= _MAX_CATEGORIES
        or len(allowed) != len(values)
        or len(set(allowed)) != len(allowed)
    ):
        raise APIError(ErrorCode.INVALID_CATEGORY, field="categories")
    return cast(list[Category], allowed)


def _read_region(db: Session, share_id: UUID, user_id: UUID) -> SearchRegion:
    """권한을 확인하고 검색할 지역을 읽는다. 행은 잠그지 않고 읽기 트랜잭션을 끝낸다."""
    share = db.get(SharedItem, share_id)
    if share is None:
        raise APIError(ErrorCode.NOT_FOUND)
    require_trip_member(db, share.trip_id, user_id)
    _require_needs_confirmation(share)
    region = _search_region(db.get_one(Trip, share.trip_id))
    db.rollback()
    return region


def _require_needs_confirmation(share: SharedItem) -> None:
    """확인 대기(NEEDS_CONFIRMATION) 항목만 확정할 수 있다(api.md 8.1)."""
    if share.status != ShareStatus.NEEDS_CONFIRMATION:
        raise APIError(ErrorCode.INVALID_STATE)


def _search_region(trip: Trip) -> SearchRegion:
    """목록의 지역은 사각 범위로, 직접 입력한 지역은 이름으로 검색한다(D36, D38)."""
    region = REGIONS.get(trip.region_code or "")
    return region if region is not None else SearchRegion(trip.region_name)


def _save(
    db: Session,
    share_id: UUID,
    user_id: UUID,
    found: PlaceSuggestion | ErrorCode,
    categories: list[Category] | None,
    reason: str | None,
    may_add_place: bool,
) -> ConfirmResult:
    return _retry_sqlite_busy(
        db, lambda: _save_once(db, share_id, user_id, found, categories, reason, may_add_place)
    )


def _retry_sqlite_busy[Result](db: Session, operation: Callable[[], Result]) -> Result:
    """SQLite가 잠겨 있으면 트랜잭션을 되돌린 뒤 최대 3회 다시 시도한다(D41)."""
    retries = 0
    while True:
        try:
            return operation()
        except OperationalError as error:
            # 읽기 트랜잭션을 되돌려 먼저 쓰기를 시작한 요청이 커밋할 수 있게 한다.
            db.rollback()
            if retries == _MAX_SAVE_RETRIES or not _is_sqlite_busy(error):
                raise
            sleep(0.01 * 2**retries)
            retries += 1


def _is_sqlite_busy(error: OperationalError) -> bool:
    # 확장 오류 코드의 하위 8비트는 기본 결과 코드다.
    code = getattr(error.orig, "sqlite_errorcode", 0)
    return (code & 0xFF) == sqlite3.SQLITE_BUSY


def _save_once(
    db: Session,
    share_id: UUID,
    user_id: UUID,
    found: PlaceSuggestion | ErrorCode,
    categories: list[Category] | None,
    reason: str | None,
    may_add_place: bool,
) -> ConfirmResult:
    """공유 항목 행을 잠근 뒤 Place와 후보를 찾거나 만들고 공유 항목을 확정한다.

    잠근 뒤 멤버십과 상태를 다시 본다. 검색 중에 다른 요청이 확정하거나 버린 항목은 409, 여행방에서
    빠진 멤버는 403이고 덮어쓰지 않는다. 그다음에 검색 오류(found가 ErrorCode)를 알린다.
    """
    share = share_repo.get_share_for_update(db, share_id)
    if share is None:
        raise APIError(ErrorCode.NOT_FOUND)
    require_trip_member(db, share.trip_id, user_id)
    _require_needs_confirmation(share)
    if isinstance(found, ErrorCode):
        raise APIError(found)
    if categories is None:
        categories = found.category_hint
    trip_id = share.trip_id
    place = _find_or_add_place(db, found, may_add_place)
    place_id = place.id
    # 이 여행방에 같은 장소의 후보가 있으면 출처만 더하고 범주와 이유는 그대로 둔다.
    # 후보 행은 공유 항목 다음에 잠근다(SharedItem → Candidate). 같은 후보에 병합하는 요청은
    # 앞 요청이 커밋한 뒤 출처를 세므로 source_count가 1씩 늘어난다.
    existing = candidate_repo.find_candidate_for_update(db, trip_id, place_id)
    if existing is not None:
        candidate, merged = existing, True
    else:
        new_candidate = Candidate(
            trip_id=trip_id,
            place_id=place_id,
            added_by=user_id,
            categories=list(categories),
            reason=reason,
            status=CandidateStatus.ACTIVE,
        )
        candidate, created = _add_or_find(
            db,
            new_candidate,
            candidate_repo.add_candidate,
            lambda: candidate_repo.find_candidate_for_update(db, trip_id, place_id),
            _CANDIDATE_KEY,
        )
        merged = not created
    candidate_id = candidate.id
    share.status = ShareStatus.CONFIRMED
    share.candidate_id = candidate_id
    share.fail_reason = None
    source_count = candidate_repo.count_confirmed_sources(db, candidate_id)
    db.commit()
    return ConfirmResult(candidate_id, merged=merged, source_count=source_count)


def _find_or_add_place(db: Session, suggestion: PlaceSuggestion, may_add_place: bool) -> Place:
    """같은 장소의 Place가 있으면 그 행을 쓴다(D45).

    새 Place를 저장할 수 없는 검색 결과면 503 EXTERNAL_UNAVAILABLE이고 아무것도 저장하지 않는다.
    """
    provider = Provider(suggestion.provider)
    place_id = suggestion.provider_place_id
    place = candidate_repo.find_place(db, provider, place_id)
    if place is not None:
        return place
    if not may_add_place:
        raise APIError(ErrorCode.EXTERNAL_UNAVAILABLE)
    new_place = Place(
        provider=provider,
        provider_place_id=place_id,
        name=suggestion.name,
        address=suggestion.address,
        road_address=suggestion.road_address,
        lat=suggestion.lat,
        lng=suggestion.lng,
        category_group_code=suggestion.category_group_code,
        place_url=suggestion.place_url,
    )
    saved, _ = _add_or_find(
        db,
        new_place,
        candidate_repo.add_place,
        lambda: candidate_repo.find_place(db, provider, place_id),
        _PLACE_KEY,
    )
    return saved


def _add_or_find[Row](
    db: Session,
    row: Row,
    add: Callable[[Session, Row], None],
    find: Callable[[], Row | None],
    key: _UniqueKey,
) -> tuple[Row, bool]:
    """savepoint 안에서 행을 저장한다. 저장했으면 (row, True)다.

    다른 요청이 같은 키의 행을 먼저 저장해 key 유니크 제약에 걸리면 savepoint만 되돌린다. 잠근 공유
    항목은 그대로 두고, 먼저 저장된 행을 다시 찾아 (그 행, False)를 돌려준다(D45). 다른 제약에
    걸리면 그대로 다시 발생시킨다.
    """
    try:
        with db.begin_nested():
            add(db, row)
    except IntegrityError as error:
        if not _violates(error, key):
            raise
        saved = find()
        if saved is None:
            raise
        return saved, False
    return row, True


def _violates(error: IntegrityError, key: _UniqueKey) -> bool:
    """key 유니크 제약 위반인지 본다.

    PostgreSQL은 SQLSTATE와 제약 이름, SQLite는 확장 오류 코드와 메시지의 충돌 열로 구분한다.
    """
    original = error.orig
    if isinstance(original, psycopg.Error):
        return (
            original.sqlstate == _PG_UNIQUE_VIOLATION
            and original.diag.constraint_name == key.constraint
        )
    if isinstance(original, sqlite3.IntegrityError):
        return (
            original.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_UNIQUE
            and str(original) == f"UNIQUE constraint failed: {key.columns}"
        )
    return False


# --- 후보 조회와 수정(S-08). S-09~S-11도 아래 요약·집계 함수를 쓴다. ---

CandidateSort = Literal["votes", "created"]
_HARD_REASON_ORDER = {reason: index for index, reason in enumerate(HardReason)}


@dataclass(frozen=True)
class VoteCounts:
    """의사 집계(api.md 6.12)."""

    want: int
    neutral: int
    hard: int
    voted: int  # 의사를 밝힌 멤버 수
    not_voted: int  # 멤버 수 - voted


@dataclass(frozen=True)
class CandidateView:
    """후보 요약(CandidateSummary, api.md 6.13)에 필요한 값."""

    candidate: Candidate
    place: Place
    added_by_nickname: str
    source_count: int
    votes: VoteCounts
    my_vote: Vote | None  # 요청한 사용자 본인의 의사(D16)
    hard_reasons: list[tuple[HardReason, int]]


@dataclass(frozen=True)
class CandidateDetailView:
    """후보 상세(CandidateDetail, api.md 6.14)에 필요한 값."""

    summary: CandidateView
    sources: list[tuple[SharedItem, str]]  # (공유 항목, 공유한 사람의 닉네임), 등록순
    hard_memos: list[tuple[HardReason, str]]  # (사유, 메모), 작성자 없음(D16)


def count_votes(votes: Iterable[Vote], member_count: int) -> VoteCounts:
    """멤버의 의사를 센다. votes에는 지금 여행방 멤버의 의사만 넘긴다."""
    choices = Counter(vote.choice for vote in votes)
    voted = choices.total()
    return VoteCounts(
        want=choices[Choice.WANT],
        neutral=choices[Choice.NEUTRAL],
        hard=choices[Choice.HARD],
        voted=voted,
        not_voted=member_count - voted,
    )


def count_hard_reasons(votes: Iterable[Vote]) -> list[tuple[HardReason, int]]:
    """'어려워요' 사유별 인원. 인원이 많은 순이고, 같으면 HardReason 정의 순이다."""
    reasons = Counter(
        vote.hard_reason
        for vote in votes
        if vote.choice == Choice.HARD and vote.hard_reason is not None
    )
    return sorted(reasons.items(), key=lambda item: (-item[1], _HARD_REASON_ORDER[item[0]]))


def list_hard_memos(votes: Iterable[Vote]) -> list[tuple[HardReason, str]]:
    """비어 있지 않은 '어려워요' 메모를 작성자 없이 돌려준다(D16).

    사유 정의 순, 같은 사유 안에서는 메모 글자 순이다. 작성자를 짐작할 수 있는 작성 순서는
    쓰지 않는다.
    """
    memos = [
        (vote.hard_reason, vote.memo.strip())
        for vote in votes
        if vote.choice == Choice.HARD
        and vote.hard_reason is not None
        and vote.memo is not None
        and vote.memo.strip()
    ]
    return sorted(memos, key=lambda item: (_HARD_REASON_ORDER[item[0]], item[1]))


def _candidate_view(
    candidate: Candidate,
    place: Place,
    added_by_nickname: str,
    source_count: int,
    votes: Sequence[Vote],
    member_count: int,
    user_id: UUID,
) -> CandidateView:
    return CandidateView(
        candidate=candidate,
        place=place,
        added_by_nickname=added_by_nickname,
        source_count=source_count,
        votes=count_votes(votes, member_count),
        my_vote=next((vote for vote in votes if vote.user_id == user_id), None),
        hard_reasons=count_hard_reasons(votes),
    )


def summarize_candidates(
    db: Session, trip_id: UUID, user_id: UUID, candidates: Sequence[Candidate]
) -> list[CandidateView]:
    """한 여행방의 후보들을 받은 순서대로 요약한다.

    장소, 닉네임, 출처 수, 멤버 수, 의사를 한 번씩 모아 읽는다. 후보 수와 관계없이 쿼리 수가 같다.
    의사는 지금 여행방 멤버의 것만 센다.
    """
    if not candidates:
        return []
    ids = [candidate.id for candidate in candidates]
    places = candidate_repo.get_places(db, {candidate.place_id for candidate in candidates})
    nicknames = candidate_repo.get_nicknames(
        db, trip_id, {candidate.added_by for candidate in candidates}
    )
    source_counts = candidate_repo.count_sources(db, ids)
    member_count = candidate_repo.count_members(db, trip_id)
    votes: defaultdict[UUID, list[Vote]] = defaultdict(list)
    for vote in candidate_repo.list_member_votes(db, trip_id, ids):
        votes[vote.candidate_id].append(vote)
    return [
        _candidate_view(
            candidate,
            places[candidate.place_id],
            nicknames[candidate.added_by],
            source_counts.get(candidate.id, 0),
            votes[candidate.id],
            member_count,
            user_id,
        )
        for candidate in candidates
    ]


def sort_candidates(views: Iterable[CandidateView], sort: CandidateSort) -> list[CandidateView]:
    """api.md 9장의 정렬. 등록 시각이 같으면 후보 ID 순이다.

    votes: 가고 싶어요 많은 순 → 상관없어요 많은 순 → 먼저 등록한 순.
    created: 먼저 등록한 순.
    """

    def created(view: CandidateView) -> tuple[datetime, UUID]:
        return view.candidate.created_at, view.candidate.id

    if sort == "created":
        return sorted(views, key=created)
    return sorted(views, key=lambda view: (-view.votes.want, -view.votes.neutral, *created(view)))


def get_candidate_for_member(db: Session, candidate_id: UUID, user_id: UUID) -> Candidate:
    """후보가 없으면 404, 후보의 여행방 멤버가 아니면 403이다."""
    candidate = db.get(Candidate, candidate_id)
    if candidate is None:
        raise APIError(ErrorCode.NOT_FOUND)
    require_trip_member(db, candidate.trip_id, user_id)
    return candidate


def list_candidates(
    db: Session, trip_id: UUID, user_id: UUID, *, category: str | None, sort: CandidateSort
) -> list[CandidateView]:
    """후보 목록(api.md 7.16). ACTIVE와 CONFIRMED 후보를 모두 준다.

    범주 중 하나라도 category와 같으면 포함한다(D17). 허용값 밖의 category는 여행방을 보기 전에
    422 INVALID_CATEGORY다.
    """
    if category is not None and category not in _CATEGORIES:
        raise APIError(ErrorCode.INVALID_CATEGORY, field="category")
    require_trip_member(db, trip_id, user_id)
    candidates = candidate_repo.list_trip_candidates(db, trip_id)
    if category is not None:
        candidates = [candidate for candidate in candidates if category in candidate.categories]
    return sort_candidates(summarize_candidates(db, trip_id, user_id, candidates), sort)


def get_candidate_detail(db: Session, candidate_id: UUID, user_id: UUID) -> CandidateDetailView:
    """후보 상세(api.md 7.17). 출처는 등록순이다."""
    candidate = get_candidate_for_member(db, candidate_id, user_id)
    trip_id = candidate.trip_id
    places = candidate_repo.get_places(db, [candidate.place_id])
    nicknames = candidate_repo.get_nicknames(db, trip_id, [candidate.added_by])
    member_count = candidate_repo.count_members(db, trip_id)
    sources = candidate_repo.list_sources(db, candidate_id)
    votes = candidate_repo.list_member_votes(db, trip_id, [candidate_id])
    return CandidateDetailView(
        summary=_candidate_view(
            candidate,
            places[candidate.place_id],
            nicknames[candidate.added_by],
            len(sources),
            votes,
            member_count,
            user_id,
        ),
        sources=sources,
        hard_memos=list_hard_memos(votes),
    )


def update_candidate[Result](
    db: Session,
    candidate_id: UUID,
    user_id: UUID,
    *,
    fields: Collection[str],
    categories: Sequence[object] | None,
    reason: str | None,
    build_response: Callable[[CandidateView], Result],
) -> Result:
    """보낸 필드만 고친다(api.md 7.18, D24). fields는 요청 본문에 있던 필드 이름이다.

    본문 오류(422)를 후보 확인(404, 403)보다 먼저 알린다. 범주는 보낸 순서대로 저장한다
    (categories[0]이 대표 범주, D17). reason이 None이면 추천 이유를 지운다. 확정된 후보도 고친다.
    저장한 값에서 응답을 조립한 뒤 커밋한다.
    """
    if "categories" not in fields and "reason" not in fields:
        raise APIError(ErrorCode.INVALID_INPUT)
    chosen: list[Category] | None = None
    if "categories" in fields:
        if categories is None:
            raise APIError(ErrorCode.INVALID_CATEGORY, field="categories")
        chosen = _validate_categories(categories)

    def save() -> Result:
        candidate = candidate_repo.get_candidate_for_update(db, candidate_id)
        if candidate is None:
            raise APIError(ErrorCode.NOT_FOUND)
        require_trip_member(db, candidate.trip_id, user_id)
        # SQLite에서는 같은 값을 보낸 경우도 쓰기를 시도해 오래된 읽기에서 재시도한다.
        if chosen is not None:
            candidate.categories = list(chosen)
            flag_modified(candidate, "categories")
        if "reason" in fields:
            candidate.reason = reason
            flag_modified(candidate, "reason")
        db.flush()
        [summary] = summarize_candidates(db, candidate.trip_id, user_id, [candidate])
        response = build_response(summary)
        db.commit()
        return response

    return _retry_sqlite_busy(db, save)
