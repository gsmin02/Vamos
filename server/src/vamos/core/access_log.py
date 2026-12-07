"""Uvicorn 접근 로그에서 초대 토큰 가리기(D21)."""

import logging
import re
from collections.abc import Mapping
from urllib.parse import quote, unquote

ACCESS_LOGGER = "uvicorn.access"
# 거부된 WebSocket 핸드셰이크처럼 요청 주소가 접근 로그 대신 오류 로그에 남는 경우가 있다(D37).
ERROR_LOGGER = "uvicorn.error"

# 초대 토큰이 든 경로: /i/{token}, /v1/invites/{token}/join(api.md 6.3)
_INVITE_PATH_SEGMENT = re.compile(r"(/i/|/v1/invites/)[^/]+")
# 경로로 시작하지 않는 문자열(로그 줄, 전체 URL)에서 초대 경로와 그 뒤 경로·쿼리를 찾는다.
_INVITE_TOKEN_IN_TEXT = re.compile(r'(/i/|/v1/invites/)[^/?#\s"]+([^?#\s"]*)(?:\?[^#\s"]*)?')
# 다시 인코딩할 때 그대로 둘 문자. 경로·쿼리 구분 문자와 가림 표시(*)다.
_SAFE = "/?#&=:@!$'()*+,;~"


def mask_invite_tokens(text: str) -> str:
    """초대 경로의 토큰 자리를 `***`로 바꾸고 요청의 쿼리 전체를 제거한다.

    서버는 경로를 한 번 URL 디코딩한 뒤 라우팅하므로 `/i%2F{token}`도 초대 경로다. 디코딩한 값에서
    초대 경로를 찾고, 인코딩이 있던 값은 가린 뒤 다시 인코딩해 제어 문자가 로그에 그대로 들어가지
    않게 한다. 경로로 시작하지 않는 문자열은 초대 경로 뒤에 붙은 쿼리를 지운다.
    """
    if text.startswith("/"):
        path = text.partition("?")[0]
        decoded_path = unquote(path)
        masked_path, matches = _INVITE_PATH_SEGMENT.subn(r"\1***", decoded_path)
        if matches:
            return masked_path if decoded_path == path else quote(masked_path, safe=_SAFE)
    decoded = unquote(text)
    if _INVITE_TOKEN_IN_TEXT.search(decoded) is None:
        return text
    masked = _INVITE_TOKEN_IN_TEXT.sub(r"\1***\2", decoded)
    return masked if decoded == text else quote(masked, safe=_SAFE)


def _mask_value(value: object) -> object:
    return mask_invite_tokens(value) if isinstance(value, str) else value


class InviteTokenFilter(logging.Filter):
    """로그 기록의 메시지와 인자에서 초대 토큰을 가린다. 기록은 버리지 않는다."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_invite_tokens(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(_mask_value(arg) for arg in record.args)
        elif isinstance(record.args, Mapping):
            record.args = {key: _mask_value(value) for key, value in record.args.items()}
        return True


def install_access_log_filter() -> None:
    """`uvicorn.access`와 `uvicorn.error` 로거에 필터를 한 번만 단다.

    Uvicorn은 앱을 불러오기 전에 로깅을 설정하고, 그 설정(dictConfig)은 로거의 필터를 지우지 않는다.
    """
    for name in (ACCESS_LOGGER, ERROR_LOGGER):
        logger = logging.getLogger(name)
        if not any(isinstance(existing, InviteTokenFilter) for existing in logger.filters):
            logger.addFilter(InviteTokenFilter())
