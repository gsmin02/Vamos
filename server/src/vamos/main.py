from fastapi import FastAPI

from vamos.adapters.cache import TTLCache
from vamos.adapters.place_search_lifespan import place_search_lifespan
from vamos.api import (
    candidates,
    comments,
    decisions,
    devices,
    health,
    invites,
    results,
    shares,
    trips,
    votes,
)
from vamos.core.access_log import install_access_log_filter
from vamos.core.auth import DeviceAuthMiddleware
from vamos.core.errors import ErrorMiddleware, exception_handlers
from vamos.core.rate_limit import (
    DEVICE_REGISTRATION_WINDOW_SECONDS,
    DEVICE_REGISTRATIONS_PER_WINDOW,
    RateLimiter,
)


def create_app() -> FastAPI:
    install_access_log_filter()
    app = FastAPI(
        title="Vamos API",
        version="0.1.0",
        exception_handlers=exception_handlers,
        lifespan=place_search_lifespan,
    )
    app.state.rate_limiter = RateLimiter()
    app.state.device_rate_limiter = RateLimiter(
        DEVICE_REGISTRATIONS_PER_WINDOW, DEVICE_REGISTRATION_WINDOW_SECONDS
    )
    app.state.link_metadata_cache = TTLCache()
    app.state.place_search_cache = TTLCache()
    app.add_middleware(DeviceAuthMiddleware)
    app.add_middleware(ErrorMiddleware)
    app.include_router(health.router)
    app.include_router(devices.router)
    app.include_router(trips.router)
    app.include_router(shares.router)
    app.include_router(invites.router)
    app.include_router(candidates.router)
    app.include_router(votes.router)
    app.include_router(results.router)
    app.include_router(decisions.router)
    app.include_router(comments.router)
    return app


app = create_app()
