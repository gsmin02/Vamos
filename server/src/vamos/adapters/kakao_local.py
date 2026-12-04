"""Kakao Local API의 키워드 장소 검색."""

import httpx2
from pydantic import BaseModel, Field, SecretStr, ValidationError

from vamos.adapters.place_search import MAX_RESULTS, PlaceSearchError, PlaceSuggestion, SearchRegion

_KEYWORD_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"


class _KakaoDocument(BaseModel):
    id: str
    place_name: str
    address_name: str | None = None
    road_address_name: str | None = None
    x: float = Field(ge=-180, le=180)
    y: float = Field(ge=-90, le=90)
    category_group_code: str | None = None
    place_url: str | None = None

    def to_suggestion(self) -> PlaceSuggestion:
        return PlaceSuggestion(
            provider_place_id=self.id,
            name=self.place_name,
            address=self.address_name or None,
            road_address=self.road_address_name or None,
            lat=self.y,
            lng=self.x,
            category_group_code=self.category_group_code or None,
            place_url=self.place_url or None,
        )


class _KakaoResults(BaseModel):
    documents: list[_KakaoDocument]


class KakaoLocalPlaceSearchProvider:
    def __init__(self, api_key: SecretStr, client: httpx2.Client) -> None:
        self._api_key = api_key
        self._client = client

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        params = {"query": query, "size": str(MAX_RESULTS)}
        if region.rect is None:
            params["query"] = f"{region.name} {query}"
        else:
            rect = region.rect
            params["rect"] = f"{rect.min_lng},{rect.min_lat},{rect.max_lng},{rect.max_lat}"

        try:
            response = self._client.get(
                _KEYWORD_URL,
                params=params,
                headers={"Authorization": f"KakaoAK {self._api_key.get_secret_value()}"},
                follow_redirects=False,
            )
            response.raise_for_status()
        except httpx2.HTTPError:
            raise PlaceSearchError("Kakao Local request failed") from None

        try:
            results = _KakaoResults.model_validate_json(response.content)
        except ValidationError:
            raise PlaceSearchError("Invalid Kakao Local search response") from None
        return [document.to_suggestion() for document in results.documents[:MAX_RESULTS]]
