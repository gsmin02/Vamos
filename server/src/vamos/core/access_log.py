"""Uvicorn 접근 로그에서 초대 토큰 가리기(D21)."""

import logging
import re
from urllib.parse import quote, unquote

ACCESS_LOGGER = "uvicorn.access"

# 초대 토큰이 든 경로: /i/{token}, /v1/invites/{token}/join(api.md 6.3)
_INVITE_PATH_SEGMENT = re.compile(r"(/i/|/v1/invites/)[^/]+")
_INVITE_TOKEN_IN_PATH = re.compile(r"(/i/|/v1/invites/)[^/?#\s]+")
# 다시 인코딩할 때 그대로 둘 문자. 경로·쿼리 구분 문자와 가림 표시(*)다.
_SAFE = "/?#&=:@!$'()*+,;~"


def mask_invite_tokens(text: str) -> str:
    """초대 경로의 토큰 자리를 `***`로 바꾸고 요청의 쿼리 전체를 제거한다.

    서버는 경로를 한 번 URL 디코딩한 뒤 라우팅하므로 `/i%2F{token}`도 초대 경로다. 디코딩한 값에서
    초대 경로를 찾고, 인코딩이 있던 값은 가린 뒤 다시 인코딩해 제어 문자가 로그에 그대로 들어가지
    않게 한다.
    """
    if text.startswith("/"):
        path = text.partition("?")[0]
        decoded_path = unquote(path)
        masked_path, matches = _INVITE_PATH_SEGMENT.subn(r"\1***", decoded_path)
        if matches:
            return masked_path if decoded_path == path else quote(masked_path, safe=_SAFE)
    decoded = unquote(text)
    if _INVITE_TOKEN_IN_PATH.search(decoded) is None:
        return text
    masked = _INVITE_TOKEN_IN_PATH.sub(r"\1***", decoded)
    return masked if decoded == text else quote(masked, safe=_SAFE)


class InviteTokenFilter(logging.Filter):
    """로그 기록의 메시지와 인자에서 초대 토큰을 가린다. 기록은 버리지 않는다."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_invite_tokens(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(
                mask_invite_tokens(arg) if isinstance(arg, str) else arg for arg in record.args
            )
        return True


def install_access_log_filter() -> None:
    """`uvicorn.access` 로거에 필터를 한 번만 단다.

    Uvicorn은 앱을 불러오기 전에 로깅을 설정하고, 그 설정(dictConfig)은 로거의 필터를 지우지 않는다.
    """
    logger = logging.getLogger(ACCESS_LOGGER)
    if not any(isinstance(existing, InviteTokenFilter) for existing in logger.filters):
        logger.addFilter(InviteTokenFilter())
