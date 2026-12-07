"""초대 안내 페이지. 초대 링크를 연 브라우저에 앱 열기와 설치 안내를 보여 준다."""

from html import escape
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, status
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from vamos.repositories.db import get_session
from vamos.services import invite_service

router = APIRouter(tags=["invites"])

# 토큰이 든 주소가 캐시나 다른 사이트의 Referer로 퍼지지 않게 한다(설계서 16.1).
# HTML을 읽지 않는 크롤러의 색인, MIME 추측, 다른 사이트의 프레임 삽입도 막는다.
_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Robots-Tag": "noindex",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}

_PAGE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{title}</title>
</head>
<body>
{body}
</body>
</html>
"""

_INVITED = """<h1>바모스 여행방에 초대받았어요</h1>
<p>앱이 열리면 닉네임을 입력해 참여해 주세요.</p>
<p><a id="open-app" href="{deep_link}">앱에서 열기</a></p>
<h2>앱이 없나요?</h2>
<p>바모스 앱을 설치한 뒤 이 링크를 다시 열거나 "앱에서 열기"를 눌러 주세요.
설치 파일은 초대한 사람에게 받을 수 있어요.</p>
<script>window.location.href = document.getElementById("open-app").href;</script>"""

_EXPIRED = """<h1>만료된 초대예요</h1>
<p>초대한 사람에게 새 초대 링크를 요청해 주세요.</p>"""


@router.get("/i/{invite_token}", response_class=HTMLResponse)
def invite_page(invite_token: str, db: Annotated[Session, Depends(get_session)]) -> HTMLResponse:
    if invite_service.find_invited_trip(db, invite_token) is None:
        # 만료 페이지에는 토큰을 넣지 않는다.
        return HTMLResponse(
            _PAGE.format(title="만료된 초대", body=_EXPIRED),
            status_code=status.HTTP_410_GONE,
            headers=_HEADERS,
        )
    deep_link = f"vamos://join/{quote(invite_token, safe='')}"
    body = _INVITED.format(deep_link=escape(deep_link, quote=True))
    return HTMLResponse(_PAGE.format(title="바모스 초대", body=body), headers=_HEADERS)
