from fastapi import FastAPI

from vamos.adapters.place_search_lifespan import place_search_lifespan
from vamos.api import health


def create_app() -> FastAPI:
    app = FastAPI(title="Vamos API", version="0.1.0", lifespan=place_search_lifespan)
    app.include_router(health.router)
    return app


app = create_app()
