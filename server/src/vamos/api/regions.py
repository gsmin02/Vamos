"""여행방 지역 목록 API."""

from fastapi import APIRouter
from pydantic import BaseModel

from vamos.core.regions import REGIONS

router = APIRouter(tags=["regions"])


class Region(BaseModel):
    code: str
    name: str


class RegionList(BaseModel):
    regions: list[Region]


@router.get("/regions")
def list_regions() -> RegionList:
    return RegionList(
        regions=[Region(code=code, name=region.name) for code, region in REGIONS.items()]
    )
