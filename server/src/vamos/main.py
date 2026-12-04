from fastapi import FastAPI

from vamos.api import health
from vamos.core.errors import exception_handlers


def create_app() -> FastAPI:
    app = FastAPI(title="Vamos API", version="0.1.0", exception_handlers=exception_handlers)
    app.include_router(health.router)
    return app


app = create_app()
