"""공통 API 오류와 응답 형식."""

import logging
from collections.abc import Callable, Coroutine, Mapping
from enum import Enum
from typing import Any

from fastapi import Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger(__name__)


class ErrorCode(Enum):
    INVALID_URL = (400, "링크를 찾지 못했어요. 장소명을 입력해 주세요.")
    INVALID_INPUT = (422, "입력값을 확인해 주세요.")
    INVALID_CATEGORY = (422, "범주는 1~3개를 골라 주세요.")
    HARD_REASON_REQUIRED = (422, "어려워요를 고르면 사유를 선택해야 해요.")
    INVALID_IMAGE = (422, "이미지는 JPG·PNG 10MB 이하만 올릴 수 있어요.")
    PLACE_NOT_FOUND = (422, "검색 결과가 바뀌었어요. 다시 검색해 주세요.")
    AI_NO_RESULT = (422, "AI도 찾지 못했어요. 직접 검색해 주세요.")
    UNAUTHORIZED = (401, "다시 시작해 주세요.")
    NOT_A_MEMBER = (403, "여행방 멤버만 볼 수 있어요.")
    HOST_ONLY = (403, "방장만 할 수 있어요.")
    NOT_FOUND = (404, "찾을 수 없어요.")
    NICKNAME_TAKEN = (409, "이미 쓰는 닉네임이에요.")
    CANDIDATE_LOCKED = (409, "확정된 후보는 의사를 바꿀 수 없어요.")
    INVALID_STATE = (409, "이미 처리된 항목이에요.")
    INVITE_EXPIRED = (410, "만료된 초대예요.")
    RATE_LIMITED = (429, "잠시 후 다시 시도해 주세요.")
    INTERNAL_ERROR = (500, "잠시 후 다시 시도해 주세요.")
    EXTERNAL_UNAVAILABLE = (503, "지금은 장소를 찾을 수 없어요. 나중에 다시 시도해 주세요.")

    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        self.message = message


class APIError(Exception):
    def __init__(
        self,
        code: ErrorCode,
        *,
        field: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(code.name)
        self.code = code
        self.field = field
        self.headers = headers


def error_response(error: APIError, *, status_code: int | None = None) -> JSONResponse:
    status = error.code.status_code if status_code is None else status_code
    level = logging.ERROR if status >= 500 else logging.INFO
    logger.log(level, "%s", error.code.name)
    return JSONResponse(
        {"error": {"code": error.code.name, "message": error.code.message, "field": error.field}},
        status_code=status,
        headers=error.headers,
    )


async def handle_api_error(_request: Request, error: APIError) -> JSONResponse:
    return error_response(error)


async def handle_http_error(_request: Request, error: HTTPException) -> JSONResponse:
    status = error.status_code
    # FastAPI는 JSON 디코딩 중 UnicodeDecodeError를 HTTP 400으로 감싼다.
    if status == 400 and isinstance(error.__cause__, UnicodeDecodeError):
        return error_response(APIError(ErrorCode.INVALID_INPUT, headers=error.headers))

    code = {
        401: ErrorCode.UNAUTHORIZED,
        403: ErrorCode.NOT_A_MEMBER,
        404: ErrorCode.NOT_FOUND,
        429: ErrorCode.RATE_LIMITED,
        503: ErrorCode.EXTERNAL_UNAVAILABLE,
    }.get(status, ErrorCode.INVALID_INPUT if status < 500 else ErrorCode.INTERNAL_ERROR)
    return error_response(APIError(code, headers=error.headers), status_code=status)


async def handle_validation_error(_request: Request, error: RequestValidationError) -> JSONResponse:
    for issue in error.errors():
        location = issue["loc"]
        if len(location) > 1 and isinstance(location[1], str):
            return error_response(APIError(ErrorCode.INVALID_INPUT, field=location[1]))
    return error_response(APIError(ErrorCode.INVALID_INPUT))


exception_handlers: dict[
    int | type[Exception], Callable[[Request, Any], Coroutine[Any, Any, Response]]
] = {
    APIError: handle_api_error,
    HTTPException: handle_http_error,
    RequestValidationError: handle_validation_error,
}


class ErrorMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def track_start(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, track_start)
        except Exception:
            # ASGI 서버까지 원본 예외가 전파되면 예외 메시지가 로그에 남을 수 있다.
            if response_started:
                logger.error("%s", ErrorCode.INTERNAL_ERROR.name)
                raise RuntimeError(ErrorCode.INTERNAL_ERROR.name) from None
            response = error_response(APIError(ErrorCode.INTERNAL_ERROR))
            await response(scope, receive, send)
