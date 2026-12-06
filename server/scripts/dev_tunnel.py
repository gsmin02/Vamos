"""개발용 HTTPS 주소를 연다(D37).

Cloudflare 임시 터널(Quick Tunnel)로 로컬 서버(http://127.0.0.1:8000)에 공개 HTTPS 주소를 붙인다.
cloudflared의 로그는 URL 쿼리를 빼고 초대 토큰 자리를 가려 터미널에 넘긴다(D21).
새 주소가 나오면 그 주소로 바꿀 설정을 보여 준다.

    cd server
    uv run scripts/dev_tunnel.py
"""

import re
import shutil
import signal
import subprocess
import sys
from urllib.parse import unquote

LOCAL_SERVER_URL = "http://127.0.0.1:8000"

# 새 주소는 cloudflared가 상자로 그린 안내 안에 있다.
# 오류 로그에 나오는 api.trycloudflare.com 같은 상자 밖 주소는 새 주소가 아니다.
TUNNEL_URL_IN_BANNER = re.compile(r"\|\s+(https://[a-z0-9-]+\.trycloudflare\.com)\s+\|")

# 초대 토큰이 든 경로: /i/{token}, /v1/invites/{token}/join(api.md 6.3)
INVITE_TOKEN_IN_PATH = re.compile(r"(/i/|/v1/invites/)[^/?#\s\"'\\]+")
# cloudflared는 공백이나 따옴표가 든 필드 값을 큰따옴표로 감싼다.
QUERY_IN_HTTP_URL = re.compile(
    r'(="https?://[^?"\\\r\n]+)\?(?:\\.|[^"\\\r\n])*|(https?://[^?\s"\\]+)\?[^\s"\\]*'
)


def tunnel_command(cloudflared: str) -> list[str]:
    # 출력을 파이프로 받으면 cloudflared는 터미널 밖에서 돈다고 보고 자동 업데이트를 켠다.
    # 업데이트로 다시 시작하면 주소가 바뀌므로 끈다.
    # cloudflared는 info 수준에서도 실패한 요청의 주소를 남긴다.
    # debug 수준은 요청 헤더(기기 토큰)까지 남기므로, 환경 변수(TUNNEL_LOGLEVEL)보다 앞서는
    # 명령줄 값으로 info를 고정한다. 파일 로그가 마스킹을 우회하지 않도록 끈다.
    return [
        cloudflared,
        "tunnel",
        # 기본 설정 파일의 ingress가 --url보다 앞서므로 빈 설정 경로를 명시한다.
        "--config=",
        "--no-autoupdate",
        "--loglevel",
        "info",
        "--logfile=",
        "--log-directory=",
        "--url",
        LOCAL_SERVER_URL,
    ]


def mask_invite_tokens(line: str) -> str:
    line = QUERY_IN_HTTP_URL.sub(r"\1\2", line)
    decoded = unquote(line)
    if decoded != line and INVITE_TOKEN_IN_PATH.search(decoded):
        return "[dev_tunnel] 인코딩된 초대 경로가 포함된 로그를 가렸습니다.\n"
    return INVITE_TOKEN_IN_PATH.sub(r"\1***", line)


def settings_guide(url: str) -> str:
    return (
        f"[dev_tunnel] 개발용 HTTPS 주소: {url}\n"
        f"[dev_tunnel] server/.env에 PUBLIC_BASE_URL={url}\n"
        f"[dev_tunnel] app/.env에 EXPO_PUBLIC_API_BASE_URL={url}\n"
        "[dev_tunnel] 두 값을 바꾼 뒤 서버와 Expo 개발 서버를 다시 시작하세요. "
        f"확인: {url}/health\n"
    )


def main() -> int:
    cloudflared = shutil.which("cloudflared")
    if cloudflared is None:
        print(
            "[dev_tunnel] cloudflared를 찾을 수 없습니다. "
            "README의 '개발용 HTTPS 주소(실기기)' 절을 보고 설치하세요.",
            file=sys.stderr,
        )
        return 1

    with subprocess.Popen(
        tunnel_command(cloudflared),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
    ) as tunnel:
        # Ctrl+C는 cloudflared도 함께 받아 스스로 정리하고 끝낸다.
        # 이 스크립트는 무시하고 cloudflared의 종료 로그까지 넘긴다.
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        assert tunnel.stdout is not None
        for line in tunnel.stdout:
            sys.stdout.write(mask_invite_tokens(line))
            found = TUNNEL_URL_IN_BANNER.search(line)
            if found:
                sys.stdout.write(settings_guide(found.group(1)))
            sys.stdout.flush()
    return tunnel.returncode


if __name__ == "__main__":
    sys.exit(main())
