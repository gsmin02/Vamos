from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from httpx2 import Client

from vamos.adapters.fake_place_search import FakePlaceSearchProvider
from vamos.adapters.kakao_local import KakaoLocalPlaceSearchProvider
from vamos.core.config import Settings


@asynccontextmanager
async def place_search_lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    if settings.place_search_provider == "fake":
        app.state.place_search_provider = FakePlaceSearchProvider()
        yield
        return

    key = settings.require_kakao_key()
    with Client(timeout=1.0) as client:
        app.state.place_search_provider = KakaoLocalPlaceSearchProvider(key, client)
        yield
