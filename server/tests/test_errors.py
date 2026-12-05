import logging
import traceback
from collections.abc import AsyncIterator

import pytest
from fastapi import Request
from fastapi.responses import StreamingResponse
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy import Engine
from starlette.exceptions import HTTPException

from vamos.core.errors import APIError, ErrorCode
from vamos.main import create_app
from vamos.repositories import db

CONTRACT_CODES = {
    "INVALID_URL": 400,
    "INVALID_INPUT": 422,
    "INVALID_CATEGORY": 422,
    "HARD_REASON_REQUIRED": 422,
    "INVALID_IMAGE": 422,
    "PLACE_NOT_FOUND": 422,
    "AI_NO_RESULT": 422,
    "UNAUTHORIZED": 401,
    "NOT_A_MEMBER": 403,
    "HOST_ONLY": 403,
    "NOT_FOUND": 404,
    "NICKNAME_TAKEN": 409,
    "CANDIDATE_LOCKED": 409,
    "INVALID_STATE": 409,
    "INVITE_EXPIRED": 410,
    "RATE_LIMITED": 429,
    "INTERNAL_ERROR": 500,
    "EXTERNAL_UNAVAILABLE": 503,
}


def test_error_codes_match_api_contract() -> None:
    assert {code.name: code.status_code for code in ErrorCode} == CONTRACT_CODES


def test_api_error_response_has_localized_message_and_field() -> None:
    app = create_app()

    @app.get("/api-error")
    def api_error() -> None:
        raise APIError(ErrorCode.HARD_REASON_REQUIRED, field="hard_reason")

    response = TestClient(app).get("/api-error")

    assert response.status_code == 422
    assert response.json() == {
        "error": {
            "code": "HARD_REASON_REQUIRED",
            "message": "어려워요를 고르면 사유를 선택해야 해요.",
            "field": "hard_reason",
        }
    }


def test_rate_limited_response_preserves_retry_after() -> None:
    app = create_app()

    @app.get("/limited")
    def limited() -> None:
        raise APIError(ErrorCode.RATE_LIMITED, headers={"Retry-After": "15"})

    response = TestClient(app).get("/limited")

    assert response.status_code == 429
    assert response.headers["Retry-After"] == "15"
    assert response.json()["error"]["code"] == "RATE_LIMITED"


@pytest.mark.parametrize(
    ("method", "path", "status", "code"),
    [("GET", "/missing", 404, "NOT_FOUND"), ("POST", "/health", 405, "INVALID_INPUT")],
)
def test_framework_errors_use_the_same_format(
    method: str, path: str, status: int, code: str
) -> None:
    response = TestClient(create_app()).request(method, path)

    assert response.status_code == status
    assert response.json() == {
        "error": {"code": code, "message": ErrorCode[code].message, "field": None}
    }
    if status == 405:
        assert response.headers["Allow"] == "GET"


def test_other_http_400_responses_keep_their_status() -> None:
    app = create_app()

    @app.get("/bad-request")
    def bad_request() -> None:
        raise HTTPException(status_code=400)

    response = TestClient(app).get("/bad-request")

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_INPUT"


class Item(BaseModel):
    name: str


class Payload(BaseModel):
    items: list[Item]


@pytest.fixture
def validation_client() -> TestClient:
    app = create_app()

    @app.post("/validate/{item_id}")
    def validate(item_id: int, limit: int, payload: Payload) -> dict[str, int]:
        return {"item_id": item_id, "limit": limit, "count": len(payload.items)}

    return TestClient(app)


@pytest.mark.parametrize(
    ("path", "body", "field"),
    [
        ("/validate/1?limit=1", '{"items":[{"name":10}]}', "items"),
        ("/validate/1?limit=1", "{}", "items"),
        ("/validate/invalid?limit=1", '{"items":[]}', "item_id"),
        ("/validate/1?limit=invalid", '{"items":[]}', "limit"),
        ("/validate/1?limit=1", '{"items":', None),
        ("/validate/1?limit=1", "", None),
    ],
)
def test_request_validation_reports_field(
    validation_client: TestClient, path: str, body: str, field: str | None
) -> None:
    response = validation_client.post(
        path, content=body, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert response.json() == {
        "error": {"code": "INVALID_INPUT", "message": "입력값을 확인해 주세요.", "field": field}
    }


def test_unexpected_error_does_not_expose_request_data(caplog: pytest.LogCaptureFixture) -> None:
    app = create_app()

    @app.post("/crash")
    async def crash(request: Request) -> None:
        body = await request.json()
        raise RuntimeError(f"{request.headers['Authorization']} {body['shared_text']}")

    token = "example-token-for-test"
    shared_text = "비공개 공유 텍스트"
    response = TestClient(app).post(
        "/crash", json={"shared_text": shared_text}, headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "INTERNAL_ERROR", "message": "잠시 후 다시 시도해 주세요.", "field": None}
    }
    assert caplog.messages == ["INTERNAL_ERROR"]
    assert caplog.records[0].exc_info is None
    assert token not in response.text
    assert shared_text not in response.text


def test_authentication_error_is_caught_by_error_middleware(
    client: TestClient, auth_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable_engine() -> Engine:
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(db, "get_engine", unavailable_engine)

    response = client.get("/v1/devices", headers=auth_headers)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_stream_error_after_response_start_does_not_expose_original_exception(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_app()
    private_message = "비공개 공유 텍스트와 토큰"

    async def body() -> AsyncIterator[bytes]:
        yield b"first chunk"
        raise RuntimeError(private_message)

    @app.get("/stream")
    async def stream() -> StreamingResponse:
        return StreamingResponse(body())

    with pytest.raises(RuntimeError, match="^INTERNAL_ERROR$") as exc_info:
        TestClient(app).get("/stream")

    trace = "".join(traceback.format_exception(exc_info.value))
    assert private_message not in trace
    assert caplog.messages == ["INTERNAL_ERROR"]
    assert caplog.records[0].exc_info is None


def test_validation_log_contains_only_error_code(
    validation_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.INFO, logger="vamos.core.errors"):
        response = validation_client.post(
            "/validate/1?limit=1",
            json={"items": "비공개 공유 텍스트"},
            headers={"Authorization": "Bearer example-token-for-test"},
        )

    assert response.status_code == 422
    assert caplog.messages == ["INVALID_INPUT"]
