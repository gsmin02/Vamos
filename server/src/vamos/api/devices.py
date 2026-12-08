"""기기 등록 API."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from vamos.core.auth import register_device
from vamos.core.rate_limit import limit_device_registration
from vamos.repositories.db import get_session

router = APIRouter(prefix="/v1", tags=["devices"])


class DeviceRegistration(BaseModel):
    user_id: UUID
    device_token: str


@router.post(
    "/devices",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(limit_device_registration)],
)
def create_device(db: Annotated[Session, Depends(get_session)]) -> DeviceRegistration:
    user_id, token = register_device(db)
    return DeviceRegistration(user_id=user_id, device_token=token)
