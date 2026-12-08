"""Kakao Local API의 키워드 장소 검색."""

import logging

import httpx2
from pydantic import BaseModel, Field, SecretStr, ValidationError

from vamos.adapters.cache import record_external_call
from vamos.adapters.place_search import MAX_RESULTS, PlaceSearchError, PlaceSuggestion, SearchRegion

_KEYWORD_URL = "https://dapi.kakao.com/v2/local/search/keyword.json"


def _strip_keyword_query(record: logging.LogRecord) -> bool:
    # httpx2 passes the request URL as the second argument of its request log.
    args = record.args
    if isinstance(args, tuple) and len(args) >= 2:
        url = args[1]
        if (isinstance(url, httpx2.URL) and str(url.copy_with(query=None)) == _KEYWORD_URL) or (
            isinstance(url, str) and url.startswith(f"{_KEYWORD_URL}?")
        ):
            record.args = (args[0], _KEYWORD_URL, *args[2:])
    return True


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
    # 사용자가 고른 장소는 Place로 저장한다(D48). 검색 결과 목록은 저장하지 않는다(D33).
    allows_place_persistence: bool = True

    def __init__(self, api_key: SecretStr, client: httpx2.Client) -> None:
        self._api_key = api_key
        self._client = client
        logging.getLogger("httpx2").addFilter(_strip_keyword_query)

    def search(self, query: str, region: SearchRegion) -> list[PlaceSuggestion]:
        params = {"query": query, "size": str(MAX_RESULTS)}
        if region.rect is None:
            params["query"] = f"{region.name} {query}"
        else:
            rect = region.rect
            params["rect"] = f"{rect.min_lng},{rect.min_lat},{rect.max_lng},{rect.max_lat}"

        results = self._request(params)
        return [document.to_suggestion() for document in results.documents[:MAX_RESULTS]]

    def _request(self, params: dict[str, str]) -> _KakaoResults:
        for _ in range(2):
            try:
                with record_external_call("kakao_local", "place_search"):
                    response = self._client.get(
                        _KEYWORD_URL,
                        params=params,
                        headers={"Authorization": f"KakaoAK {self._api_key.get_secret_value()}"},
                        follow_redirects=False,
                    )
                    response.raise_for_status()
                    return _KakaoResults.model_validate_json(response.content)
            except ValidationError:
                raise PlaceSearchError("Invalid Kakao Local search response") from None
            except httpx2.TimeoutException:
                pass
            except httpx2.HTTPStatusError as error:
                if error.response.status_code != 429 and not error.response.is_server_error:
                    break
            except httpx2.RequestError:
                break
        raise PlaceSearchError("Kakao Local request failed")
