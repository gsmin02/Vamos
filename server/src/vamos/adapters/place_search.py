"""장소 검색 인터페이스와 결과 형식(R-04).

외부 장소 API는 이 인터페이스 뒤에 둔다(설계서 11.1, NFR-009). 해석·재검색·확정(S-06, S-07)은
여행방의 지역으로 SearchRegion을 만들어 search를 부른다.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, computed_field

MAX_RESULTS = 5

Category = Literal["FOOD", "CAFE", "SIGHT", "CULTURE", "SHOP", "STAY", "ETC"]

_KAKAO_CATEGORIES: dict[str, Category] = {
    "FD6": "FOOD",
    "CE7": "CAFE",
    "AT4": "SIGHT",
    "CT1": "CULTURE",
    "MT1": "SHOP",
    "AD5": "STAY",
}


def category_hint(category_group_code: str | None) -> list[Category]:
    return [_KAKAO_CATEGORIES.get(category_group_code or "", "ETC")]


@dataclass(frozen=True)
class Rect:
    """검색용 사각 범위. 경도와 위도(WGS84)의 최솟값과 최댓값이다."""

    min_lng: float
    min_lat: float
    max_lng: float
    max_lat: float


@dataclass(frozen=True)
class SearchRegion:
    """여행 지역(설계서 13.2 Trip).

    지역 목록에서 고른 지역은 사각 범위가 있다. 직접 입력한 지역은 이름만 있고, 이때는 검색어에
    지역 이름을 붙여 검색한다.
    """

    name: str
    rect: Rect | None = None


class PlaceSuggestion(BaseModel):
    """장소 검색 결과 하나(api.md 6.9). 저장하지 않는 임시 데이터다(설계서 13.1)."""

    model_config = ConfigDict(frozen=True)

    provider: Literal["KAKAO"] = "KAKAO"
    provider_place_id: str
    name: str
    address: str | None
    road_address: str | None
    lat: float
    lng: float
    category_group_code: str | None
    place_url: str | None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def category_hint(self) -> list[Category]:
        return category_hint(self.category_group_code)


class PlaceSearchError(Exception):
    """장소 검색이 실패했다. 메시지에 검색어와 키를 넣지 않는다(설계서 16.1 로그)."""


class PlaceSearchProvider(Protocol):
    @property
    def allows_place_persistence(self) -> bool:
        """검색 결과로 새 Place를 저장해도 되는지 나타낸다(D33, D45)."""
        return False

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        """region 안에서 query로 장소를 찾아 최대 MAX_RESULTS개를 돌려준다.

        결과가 없으면 빈 목록이고, 검색을 하지 못하면 PlaceSearchError다.
        """
        ...
