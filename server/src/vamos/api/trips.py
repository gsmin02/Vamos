"""여행방 API."""

from fastapi import APIRouter

from vamos.api import regions

router = APIRouter(prefix="/v1")
router.include_router(regions.router)
