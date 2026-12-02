from fastapi import FastAPI

from vamos.api import health


def create_app() -> FastAPI:
    app = FastAPI(title="Vamos API", version="0.1.0")
    app.include_router(health.router)
    return app


app = create_app()
