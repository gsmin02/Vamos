from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from fastapi import FastAPI

from vamos.adapters.fake_place_search import FakePlaceSearchProvider
from vamos.adapters.kakao_local import KakaoLocalPlaceSearchProvider
from vamos.api import health
from vamos.core.config import Settings


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    if settings.place_search_provider == "fake":
        app.state.place_search_provider = FakePlaceSearchProvider()
        yield
        return

    key = settings.require_kakao_key()
    with httpx2.Client(timeout=1.0) as client:
        app.state.place_search_provider = KakaoLocalPlaceSearchProvider(key, client)
        yield


def create_app() -> FastAPI:
    app = FastAPI(title="Vamos API", version="0.1.0", lifespan=_lifespan)
    app.include_router(health.router)
    return app


app = create_app()
