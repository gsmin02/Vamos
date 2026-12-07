"""개발용 HTTPS 주소를 연다(D37).

Cloudflare 임시 터널(Quick Tunnel)로 로컬 서버(http://127.0.0.1:8000)에 공개 HTTPS 주소를 붙인다.
cloudflared의 로그는 URL 쿼리를 빼고 초대 토큰 자리를 가려 터미널에 넘긴다(D21).
새 주소가 나오면 그 주소로 바꿀 설정을 보여 준다.

    cd server
    uv run scripts/dev_tunnel.py
"""

import os
import re
import shutil
import signal
import subprocess
import sys
from collections.abc import Mapping
from types import FrameType
from urllib.parse import unquote

LOCAL_SERVER_URL = "http://127.0.0.1:8000"

# cloudflared에 넘길 환경 변수. 실행·로캘·임시 디렉터리·프록시·인증서 설정만 넘긴다.
# 명령줄 값을 바꿀 수 있는 cloudflared 설정(TUNNEL_*)과 셸에 남은 앱 비밀 값은 넘기지 않는다.
INHERITED_ENV = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "TZ",
        "TMPDIR",
        "TEMP",
        "TMP",
        "SYSTEMROOT",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "http_proxy",
        "https_proxy",
        "no_proxy",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
    }
)
# 종료 요청을 받은 cloudflared가 연결을 정리하며 기다릴 시간(초). 넘기면 강제로 끝낸다.
STOP_TIMEOUT = 10
# 이 신호로 스크립트만 끝나도 아래 finally에서 cloudflared를 끝낸다.
STOP_SIGNALS = (signal.SIGTERM, signal.SIGHUP)

# 새 주소는 cloudflared가 상자로 그린 안내 안에 있다.
# 오류 로그에 나오는 api.trycloudflare.com 같은 상자 밖 주소는 새 주소가 아니다.
TUNNEL_URL_IN_BANNER = re.compile(r"\|\s+(https://[a-z0-9-]+\.trycloudflare\.com)\s+\|")

# 초대 토큰이 든 경로: /i/{token}, /v1/invites/{token}/join(api.md 6.3)
INVITE_TOKEN_IN_PATH = re.compile(r"(/i/|/v1/invites/)[^/?#\s\"'\\]+")
# http(s) 주소와 스킴 없는 초대 경로 뒤의 쿼리. cloudflared는 공백이나 따옴표가 든 필드 값을
# 큰따옴표로 감싸고, 값 안의 따옴표와 역슬래시는 역슬래시로 이스케이프한다.
# 초대 경로가 반복되는 긴 줄에서 같은 구간을 다시 훑지 않도록(2차 시간 되돌아가기) 쿼리 앞
# 구간은 한 번에 끝까지 읽고(소유 수량자 `*+`, `++`), 그 구간이 `?`로 끝나는지 먼저 확인한다.
QUERY_IN_URL = re.compile(
    # 큰따옴표로 감싼 값이 주소로 시작한다. 쿼리는 닫는 따옴표까지다.
    r'(="https?://[^?"\\\r\n]+)\?(?:\\.|[^"\\\r\n])*'
    # 큰따옴표로 감싼 값 안에 초대 경로가 있다. 쿼리는 닫는 따옴표까지다.
    # 이스케이프·`?`·구간 단위로 읽고, `?` 바로 앞 구간에 초대 경로가 든 첫 구간에서 멈춘다.
    r'|(="(?:\\.|\?|(?!(?=[^?"\\\r\n]*+\?)[^?"\\\r\n]*?(?:/i/|/v1/invites/))[^?"\\\r\n]++)*+'
    r'[^?"\\\r\n]*+)\?(?:\\.|[^"\\\r\n])*'
    # 감싸지 않은 주소나 초대 경로. 쿼리는 공백까지이고 이스케이프 문자도 쿼리에 든다.
    # 구간의 첫 글자에서만 시작해, 구간이 `?`로 끝날 때만 주소나 초대 경로를 찾는다.
    r'|(?<![^?\s"\\])(?=[^?\s"\\]*+\?)'
    r'([^?\s"\\]*?(?:https?://|/i/|/v1/invites/)[^?\s"\\]*+)\?(?:\\.|[^\s"\\])*'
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


def tunnel_env(environ: Mapping[str, str]) -> dict[str, str]:
    return {name: value for name, value in environ.items() if name in INHERITED_ENV}


def mask_invite_tokens(line: str) -> str:
    line = QUERY_IN_URL.sub(r"\1\2\3", line)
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

    # 종료 신호로 끝날 때도 아래 finally에서 cloudflared를 끝내도록 예외로 바꾼다.
    for stop_signal in STOP_SIGNALS:
        signal.signal(stop_signal, _exit_on_signal)
    with subprocess.Popen(
        tunnel_command(cloudflared),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=tunnel_env(os.environ),
    ) as tunnel:
        try:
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
            tunnel.wait()
        finally:
            # 스크립트가 신호나 예외로 먼저 끝나도 cloudflared가 로컬 서버를 계속 노출하지 않는다.
            stop_tunnel(tunnel)
    return tunnel.returncode


def _exit_on_signal(signum: int, _frame: FrameType | None) -> None:
    # 정리 중에 신호가 다시 오면 kill까지 가지 못하고 끝나므로 이후 신호는 무시한다.
    for stop_signal in STOP_SIGNALS:
        signal.signal(stop_signal, signal.SIG_IGN)
    raise SystemExit(128 + signum)


def stop_tunnel(tunnel: subprocess.Popen[str]) -> None:
    if tunnel.poll() is not None:
        return
    tunnel.terminate()
    try:
        tunnel.wait(timeout=STOP_TIMEOUT)
    except subprocess.TimeoutExpired:
        tunnel.kill()
        tunnel.wait()


if __name__ == "__main__":
    sys.exit(main())
