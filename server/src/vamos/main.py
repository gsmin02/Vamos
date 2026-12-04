from fastapi import FastAPI

from vamos.api import health
from vamos.core.errors import ErrorMiddleware, exception_handlers


def create_app() -> FastAPI:
    app = FastAPI(title="Vamos API", version="0.1.0", exception_handlers=exception_handlers)
    app.add_middleware(ErrorMiddleware)
    app.include_router(health.router)
    return app


app = create_app()
