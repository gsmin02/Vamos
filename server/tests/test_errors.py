import pytest
from fastapi.testclient import TestClient

from vamos.core.errors import APIError, ErrorCode
from vamos.main import create_app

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
