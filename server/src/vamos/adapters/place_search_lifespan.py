from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, asynccontextmanager
from threading import BoundedSemaphore

from fastapi import FastAPI
from httpx2 import Client

from vamos.adapters.fake_place_search import FakePlaceSearchProvider
from vamos.adapters.kakao_local import KakaoLocalPlaceSearchProvider
from vamos.core.config import Settings


class PlaceSearchPool(ThreadPoolExecutor):
    """장소 검색 실행에 필요한 스레드와 사용 가능한 자리."""

    def __init__(self) -> None:
        workers = 16
        super().__init__(max_workers=workers, thread_name_prefix="vamos-place-search")
        self.slots = BoundedSemaphore(workers)


@asynccontextmanager
async def place_search_lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = Settings()
    with ExitStack() as stack:
        if settings.place_search_provider == "fake":
            app.state.place_search_provider = FakePlaceSearchProvider()
        else:
            key = settings.require_kakao_key()
            client = stack.enter_context(Client(timeout=1.0))
            app.state.place_search_provider = KakaoLocalPlaceSearchProvider(key, client)
        # 검색 작업을 모두 마친 뒤 HTTP 클라이언트를 닫는다.
        app.state.search_pool = stack.enter_context(PlaceSearchPool())
        yield
