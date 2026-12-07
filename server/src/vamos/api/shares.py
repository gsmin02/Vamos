"""공유 항목 API."""

from collections.abc import Callable
from datetime import datetime
from time import monotonic
from typing import Annotated, Any, Literal, TypedDict
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from pydantic import BaseModel, BeforeValidator, StringConstraints
from sqlalchemy.orm import Session

from vamos.adapters.cache import CachedPlaceSearch, LinkMetadataCache, PlaceSearchCache
from vamos.adapters.fake_place_search import FakePlaceSearchProvider
from vamos.adapters.kakao_local import KakaoLocalPlaceSearchProvider
from vamos.adapters.place_search import PlaceSearchProvider, PlaceSuggestion
from vamos.adapters.place_search_lifespan import PlaceSearchPool
from vamos.core.auth import CurrentUserId
from vamos.core.rate_limit import RateLimitedUserId
from vamos.repositories.db import get_session
from vamos.repositories.models import FailReason, SharedItem, ShareStatus, SourceType
from vamos.resolver.link_fetcher import LinkMetadataFetcher, build_link_metadata_fetcher
from vamos.services import candidate_service, resolve_service, share_service
from vamos.services.resolve_service import MAX_QUERY_LENGTH

router = APIRouter(prefix="/v1", tags=["shares"])


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


ShareText = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=2000, pattern=r"^[^\x00]*$")
]


class ShareCreate(BaseModel):
    client_request_id: Annotated[UUID, BeforeValidator(_strip)]
    url: str | None = None
    text: ShareText | None = None


class UserRef(BaseModel):
    user_id: UUID
    nickname: str


class Clue(BaseModel):
    name: str
    branch: str | None
    region: str | None


class Share(BaseModel):
    share_id: UUID
    trip_id: UUID
    status: ShareStatus
    source_type: SourceType
    source_url: str | None
    shared_text: str | None
    meta_title: str | None
    clues: list[Clue]
    fail_reason: FailReason | None
    candidate_id: UUID | None
    shared_by: UserRef
    created_at: datetime
    updated_at: datetime


class SavedShare(Share):
    duplicate: bool


class ShareList(BaseModel):
    shares: list[Share]


SearchQuery = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        min_length=1,
        max_length=MAX_QUERY_LENGTH,
        pattern=r"^[^\x00]*$",  # ShareText와 같게 NUL을 받지 않는다.
    ),
]


class ShareSearch(BaseModel):
    query: SearchQuery


ProviderPlaceId = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=40, pattern=r"^[^\x00]*$"),
]
Reason = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=200, pattern=r"^[^\x00]*$")
]


class ShareConfirm(BaseModel):
    provider: Annotated[Literal["KAKAO"], BeforeValidator(_strip)]
    provider_place_id: ProviderPlaceId
    query: SearchQuery
    # 값 검사는 INVALID_CATEGORY로 알리도록 서비스가 한다(D45).
    categories: list[Any] | None = None
    reason: Reason | None = None


class Confirmation(BaseModel):
    candidate_id: UUID
    merged: bool
    source_count: int


class ResolveResult(BaseModel):
    share_id: UUID
    status: ShareStatus
    source_type: SourceType
    query: str | None
    clues: list[Clue]
    suggestions: list[PlaceSuggestion]
    fail_reason: FailReason | None


def get_place_search(request: Request) -> PlaceSearchProvider:
    """앱 수명주기가 고른 장소 검색 구현(R-04)."""
    provider: PlaceSearchProvider = request.app.state.place_search_provider
    return provider


def get_cached_place_search(
    request: Request, provider: Annotated[PlaceSearchProvider, Depends(get_place_search)]
) -> PlaceSearchProvider:
    # Kakao Local은 캐시 없이 매번 조회한다(D33).
    if isinstance(provider, KakaoLocalPlaceSearchProvider):
        return provider
    cache: PlaceSearchCache | None = None
    if type(provider) is FakePlaceSearchProvider or getattr(provider, "cacheable", False) is True:
        cache = request.app.state.place_search_cache
    return CachedPlaceSearch(provider, cache)


def get_search_pool(request: Request) -> PlaceSearchPool | None:
    pool: PlaceSearchPool | None = getattr(request.app.state, "search_pool", None)
    return pool


def get_link_metadata_cache(request: Request) -> LinkMetadataCache:
    cache: LinkMetadataCache = request.app.state.link_metadata_cache
    return cache


def get_link_fetcher() -> LinkMetadataFetcher:
    """LINK_FETCHER 설정으로 고른 링크 메타데이터 조회 구현(R-02, D35)."""
    return build_link_metadata_fetcher()


def get_resolve_clock() -> Callable[[], float]:
    """해석 시간 예산을 재는 단조 시계(NFR-001). 테스트가 바꿔 끼운다."""
    return monotonic


def resolve_result(resolution: resolve_service.Resolution) -> ResolveResult:
    return ResolveResult(
        share_id=resolution.share_id,
        status=resolution.status,
        source_type=resolution.source_type,
        query=resolution.query,
        clues=[Clue.model_validate(clue) for clue in resolution.clues],
        suggestions=resolution.suggestions,
        fail_reason=resolution.fail_reason,
    )


class _ShareFields(TypedDict):
    share_id: UUID
    trip_id: UUID
    status: ShareStatus
    source_type: SourceType
    source_url: str | None
    shared_text: str | None
    meta_title: str | None
    clues: list[Clue]
    fail_reason: FailReason | None
    candidate_id: UUID | None
    shared_by: UserRef
    created_at: datetime
    updated_at: datetime


def share_fields(share: SharedItem, nickname: str) -> _ShareFields:
    return _ShareFields(
        share_id=share.id,
        trip_id=share.trip_id,
        status=share.status,
        source_type=share.source_type,
        source_url=share.source_url,
        shared_text=share.shared_text,
        meta_title=share.meta_title,
        clues=[Clue.model_validate(clue) for clue in share.clues or []],
        fail_reason=share.fail_reason,
        candidate_id=share.candidate_id,
        shared_by=UserRef(user_id=share.shared_by, nickname=nickname),
        created_at=share.created_at,
        updated_at=share.updated_at,
    )


@router.post("/trips/{trip_id}/shares", status_code=status.HTTP_201_CREATED)
def create_share(
    trip_id: UUID,
    request: ShareCreate,
    user_id: CurrentUserId,
    db: Annotated[Session, Depends(get_session)],
    response: Response,
) -> SavedShare:
    """새 항목이면 201, 재전송이나 같은 링크의 기존 항목이면 200이다(api.md 7.10)."""
    result = share_service.create_share(
        db,
        trip_id,
        user_id,
        client_request_id=request.client_request_id,
        url=request.url,
        text=request.text,
    )
    if not result.created:
        response.status_code = status.HTTP_200_OK
    return SavedShare(**share_fields(result.share, result.nickname), duplicate=result.duplicate)


@router.get("/trips/{trip_id}/shares")
def list_shares(
    trip_id: UUID,
    user_id: CurrentUserId,
    db: Annotated[Session, Depends(get_session)],
    statuses: Annotated[list[ShareStatus] | None, Query(alias="status")] = None,
) -> ShareList:
    """status는 여러 번 줄 수 있다. 없으면 DISCARDED를 뺀 전체다(api.md 7.11)."""
    shares = share_service.list_shares(db, trip_id, user_id, statuses)
    return ShareList(shares=[Share(**share_fields(share, nickname)) for share, nickname in shares])


@router.post("/shares/{share_id}/discard")
def discard_share(
    share_id: UUID, user_id: CurrentUserId, db: Annotated[Session, Depends(get_session)]
) -> Share:
    share, nickname = share_service.discard_share(db, share_id, user_id)
    return Share(**share_fields(share, nickname))


@router.post("/shares/{share_id}/resolve")
def resolve_share(
    share_id: UUID,
    user_id: RateLimitedUserId,
    db: Annotated[Session, Depends(get_session)],
    place_search: Annotated[PlaceSearchProvider, Depends(get_cached_place_search)],
    link_fetcher: Annotated[LinkMetadataFetcher, Depends(get_link_fetcher)],
    link_cache: Annotated[LinkMetadataCache, Depends(get_link_metadata_cache)],
    clock: Annotated[Callable[[], float], Depends(get_resolve_clock)],
    search_pool: Annotated[PlaceSearchPool | None, Depends(get_search_pool)],
    mode: resolve_service.ResolveMode = "rule",
) -> ResolveResult:
    """기본 해석. 장소를 찾지 못해도 오류가 아니라 NEEDS_INPUT으로 응답한다(api.md 7.13)."""
    resolution = resolve_service.resolve_share(
        db,
        share_id,
        user_id,
        place_search=place_search,
        link_fetcher=link_fetcher,
        link_cache=link_cache,
        mode=mode,
        clock=clock,
        search_pool=search_pool,
    )
    return resolve_result(resolution)


@router.post("/shares/{share_id}/search")
def search_share(
    share_id: UUID,
    request: ShareSearch,
    user_id: RateLimitedUserId,
    db: Annotated[Session, Depends(get_session)],
    place_search: Annotated[PlaceSearchProvider, Depends(get_cached_place_search)],
) -> ResolveResult:
    """검색어를 고쳐 다시 검색한다. 결과가 없으면 NEEDS_INPUT(NO_RESULT)이다(api.md 7.14)."""
    resolution = resolve_service.search_share(
        db, share_id, user_id, request.query, place_search=place_search
    )
    return resolve_result(resolution)


@router.post("/shares/{share_id}/confirm", status_code=status.HTTP_201_CREATED)
def confirm_share(
    share_id: UUID,
    request: ShareConfirm,
    user_id: RateLimitedUserId,
    db: Annotated[Session, Depends(get_session)],
    place_search: Annotated[PlaceSearchProvider, Depends(get_cached_place_search)],
    response: Response,
) -> Confirmation:
    """새 후보면 201, 같은 장소의 기존 후보에 출처를 더했으면 200이다(api.md 7.15)."""
    result = candidate_service.confirm_share(
        db,
        share_id,
        user_id,
        provider=request.provider,
        provider_place_id=request.provider_place_id,
        query=request.query,
        categories=request.categories,
        reason=request.reason,
        place_search=place_search,
    )
    if result.merged:
        response.status_code = status.HTTP_200_OK
    return Confirmation(
        candidate_id=result.candidate_id, merged=result.merged, source_count=result.source_count
    )
