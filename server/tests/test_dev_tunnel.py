"""개발용 HTTPS 주소 실행 스크립트(scripts/dev_tunnel.py) 테스트.

실제 cloudflared와 네트워크는 쓰지 않는다. 받은 인자를 기록하고 정해진 로그를 내는 가짜
cloudflared를 PATH 맨 앞에 둔다. 가짜 로그는 cloudflared 2026.12.0의 터미널 출력 형식을 따른다.
실행 스크립트는 허용한 환경 변수만 cloudflared에 넘기므로, 가짜의 동작은 HOME 디렉터리의
설정 파일로 정한다.
"""

import importlib.util
import json
import os
import signal
import socket
import subprocess
import sys
from http.client import HTTPConnection
from pathlib import Path
from time import monotonic, perf_counter, sleep
from types import ModuleType

import pytest
from sqlalchemy import Engine

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "dev_tunnel.py"

TUNNEL_URL = "https://seasonal-example-words-here.trycloudflare.com"

FAKE_CONFIG = "fake_cloudflared.json"

FAKE_CLOUDFLARED = f"""\
import json
import os
import sys
import time

with open(os.path.join(os.environ["HOME"], "{FAKE_CONFIG}"), encoding="utf-8") as file:
    fake = json.load(file)
if "args_file" in fake:
    with open(fake["args_file"], "w", encoding="utf-8") as file:
        json.dump(sys.argv[1:], file)
if "env_file" in fake:
    with open(fake["env_file"], "w", encoding="utf-8") as file:
        json.dump(sorted(os.environ), file)
if "pid_file" in fake:
    with open(fake["pid_file"], "w", encoding="utf-8") as file:
        file.write(str(os.getpid()))
sys.stderr.write(fake["log"])
sys.stderr.flush()
if "shutdown_log" in fake:
    try:
        time.sleep(30)
    except KeyboardInterrupt:
        sys.stderr.write(fake["shutdown_log"])
sys.exit(int(fake.get("exit_code", "0")))
"""


def _log(time: str, level: str, message: str) -> str:
    return f"2026-12-05T01:{time}Z {level} {message}\n"


def _banner(time: str, lines: list[str]) -> str:
    """cloudflared가 새 주소를 알리는 상자(cliutil.LogTable)."""
    width = max(len(line) for line in lines)
    border = "+" + "-" * (width + 4) + "+"
    rows = [border, *(f"|  {line.ljust(width)}  |" for line in lines), border]
    return "".join(_log(time, "INF", row) for row in rows)


STARTUP_LOG = (
    _log(
        "00:00",
        "INF",
        "Thank you for trying Cloudflare Tunnel. Doing so, without a Cloudflare account, is a "
        "quick way to experiment and try it out. However, be aware that these account-less "
        "Tunnels have no uptime guarantee, are subject to the Cloudflare Online Services Terms of "
        "Use (https://www.cloudflare.com/website-terms/), and Cloudflare reserves the right to "
        "investigate your use of Tunnels for violations of such terms. If you intend to use "
        "Tunnels in production you should use a pre-created named tunnel by following: "
        "https://developers.cloudflare.com/cloudflare-one/connections/connect-apps",
    )
    + _log("00:00", "INF", "Requesting new quick Tunnel on trycloudflare.com...")
    + _banner(
        "00:01",
        [
            "Your quick Tunnel has been created! Visit it at (it may take some time to be "
            "reachable):",
            TUNNEL_URL,
        ],
    )
    + _log("00:01", "INF", "Version 2026.12.0 (Checksum 0f3c)")
    + _log(
        "00:02",
        "INF",
        "Registered tunnel connection connIndex=0 connection=4d1f2a7e-0c55-4c3e-9f0a-1b2c3d4e5f60 "
        "event=0 ip=198.41.192.7 location=icn06 protocol=quic",
    )
)


@pytest.fixture(scope="session")
def fake_bin(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """가짜 cloudflared를 둔 디렉터리. macOS는 새 실행 파일의 첫 실행이 느려서 한 번만 만든다."""
    bin_dir = tmp_path_factory.mktemp("bin")
    fake = bin_dir / "cloudflared"
    fake.write_text(f"#!{sys.executable}\n{FAKE_CLOUDFLARED}", encoding="utf-8")
    fake.chmod(0o755)
    return bin_dir


def _env(path: str) -> dict[str, str]:
    return {**os.environ, "PATH": path, "PYTHONIOENCODING": "utf-8"}


def _env_with_fake(bin_dir: Path, home: Path, **fake: str) -> dict[str, str]:
    """가짜 cloudflared를 PATH 앞에 두고, 그 동작(fake)을 home의 설정 파일에 적은 환경."""
    (home / FAKE_CONFIG).write_text(json.dumps(fake), encoding="utf-8")
    return {**_env(f"{bin_dir}{os.pathsep}{os.environ['PATH']}"), "HOME": str(home)}


def _run_dev_tunnel(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )


def _cloudflared_lines(output: str) -> list[str]:
    return [line for line in output.splitlines() if line.startswith("2026-12-05T")]


def test_opens_quick_tunnel_to_local_server(fake_bin: Path, tmp_path: Path) -> None:
    args_file = tmp_path / "args.json"

    result = _run_dev_tunnel(
        _env_with_fake(fake_bin, tmp_path, log=STARTUP_LOG, args_file=str(args_file))
    )

    assert result.returncode == 0
    args = json.loads(args_file.read_text(encoding="utf-8"))
    assert args == [
        "tunnel",
        "--config=",
        "--no-autoupdate",
        "--loglevel",
        "info",
        "--logfile=",
        "--log-directory=",
        "--url",
        "http://127.0.0.1:8000",
    ]


def test_shows_settings_for_new_address(fake_bin: Path, tmp_path: Path) -> None:
    log = STARTUP_LOG + _log(
        "05:00",
        "ERR",
        'Request failed error="Incoming request ended abruptly: context canceled" connIndex=0 '
        f"dest={TUNNEL_URL}/health event=0 ip=198.41.192.7 type=http",
    )

    result = _run_dev_tunnel(_env_with_fake(fake_bin, tmp_path, log=log))

    assert _cloudflared_lines(result.stdout) == log.splitlines()
    assert result.stdout.count(f"PUBLIC_BASE_URL={TUNNEL_URL}\n") == 1
    assert result.stdout.count(f"EXPO_PUBLIC_API_BASE_URL={TUNNEL_URL}\n") == 1


def _request_failed(path: str, *, quoted: bool = False) -> str:
    """원본 서버에 닿지 못한 요청의 로그. cloudflared는 info 수준에서도 요청 주소 전체를 남긴다."""
    destination = f"{TUNNEL_URL}{path}"
    if quoted:
        destination = f'"{destination}"'
    return _log(
        "05:00",
        "ERR",
        'Request failed error="Unable to reach the origin service. The service may be down or it '
        "may not be responding to traffic from cloudflared: dial tcp 127.0.0.1:8000: connect: "
        f'connection refused" connIndex=0 dest={destination} event=0 ip=198.41.192.7 '
        "type=http",
    )


@pytest.mark.parametrize(
    ("path", "logged_path"),
    [
        pytest.param("/i/test-token", "/i/***", id="invite-page"),
        pytest.param("/v1/invites/test-token/join", "/v1/invites/***/join", id="join"),
        pytest.param("/i/test-token?from=test-query&next=room", "/i/***", id="invite-page-query"),
        pytest.param(
            "/v1/invites/test-token/join?next=%2Froom", "/v1/invites/***/join", id="join-query"
        ),
        pytest.param("/health?token=test-query", "/health", id="other-path-query"),
        pytest.param("/health?next=it's-private", "/health", id="unquoted-apostrophe-in-query"),
        pytest.param("/health?next=%2Fi%2Ftest-token", "/health", id="encoded-invite-in-query"),
        pytest.param(
            "/v1/trips/7c1e2a54-3f0b-4b8e-9b7a-2d4f1e6c8a90/invite",
            "/v1/trips/7c1e2a54-3f0b-4b8e-9b7a-2d4f1e6c8a90/invite",
            id="reissue-has-no-token",
        ),
        pytest.param("/health", "/health", id="other-path"),
    ],
)
def test_masks_invite_token_in_tunnel_log(
    fake_bin: Path, tmp_path: Path, path: str, logged_path: str
) -> None:
    result = _run_dev_tunnel(_env_with_fake(fake_bin, tmp_path, log=_request_failed(path)))

    assert result.stdout == _request_failed(logged_path)
    assert not result.stderr


def test_removes_query_from_quoted_destination(fake_bin: Path, tmp_path: Path) -> None:
    log = _request_failed(r"/health?next=\"private room\"", quoted=True)

    result = _run_dev_tunnel(_env_with_fake(fake_bin, tmp_path, log=log))

    assert result.stdout == _request_failed("/health", quoted=True)


@pytest.mark.parametrize(
    ("field", "logged_field"),
    [
        pytest.param("path=/i/test-token?from=test-query", "path=/i/***", id="relative-invite"),
        pytest.param(
            "path=/v1/invites/test-token/join?next=%2Froom",
            "path=/v1/invites/***/join",
            id="relative-join",
        ),
        pytest.param(
            r'path="/i/test-token?next=\"private room\""', 'path="/i/***"', id="quoted-relative"
        ),
        pytest.param(
            r'error="origin rejected /i/test-token?next=\"private room\" with 502"',
            'error="origin rejected /i/***"',
            id="relative-inside-quoted-message",
        ),
        pytest.param(
            r"path=/i/test-token?next=private\"room", "path=/i/***", id="escape-in-unquoted"
        ),
        pytest.param(
            rf"dest={TUNNEL_URL}/health?next=private\"room",
            f"dest={TUNNEL_URL}/health",
            id="escape-in-unquoted-url",
        ),
        pytest.param(
            r'error="bad\n/i/test-token?next=\"private room\""',
            r'error="bad\n/i/***"',
            id="escape-before-quoted-relative",
        ),
    ],
)
def test_removes_query_after_relative_invite_path(
    fake_bin: Path, tmp_path: Path, field: str, logged_field: str
) -> None:
    def line(value: str) -> str:
        return _log("05:00", "ERR", f"Request failed {value} connIndex=0 type=http")

    result = _run_dev_tunnel(_env_with_fake(fake_bin, tmp_path, log=line(field)))

    assert result.stdout == line(logged_field)
    assert "test-query" not in result.stdout
    assert "private" not in result.stdout


@pytest.fixture(scope="module")
def dev_tunnel() -> ModuleType:
    """실행 스크립트를 모듈로 불러온다. 로그 한 줄을 가리는 시간만 재는 테스트에 쓴다."""
    spec = importlib.util.spec_from_file_location("dev_tunnel", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# 리뷰에서 2차 시간 되돌아가기를 재현한 입력. 64KB가 넘는 줄에 초대 경로 시작(/i/)만 반복한다.
REPEATED_INVITE_START = "/i/" * 22_000


@pytest.mark.parametrize(
    ("line", "masked"),
    [
        pytest.param(
            f'path="{REPEATED_INVITE_START}"', f'path="{REPEATED_INVITE_START}"', id="quoted"
        ),
        pytest.param(
            f'path="{REPEATED_INVITE_START}" dest=/i/test-token?x',
            f'path="{REPEATED_INVITE_START}" dest=/i/***',
            id="quoted-query-after",
        ),
        pytest.param(
            f"path={REPEATED_INVITE_START}", f"path={REPEATED_INVITE_START}", id="unquoted"
        ),
        pytest.param(
            f"path={REPEATED_INVITE_START} dest=/i/test-token?x",
            f"path={REPEATED_INVITE_START} dest=/i/***",
            id="unquoted-query-after",
        ),
    ],
)
def test_masks_long_line_in_linear_time(dev_tunnel: ModuleType, line: str, masked: str) -> None:
    """초대 경로가 반복되는 긴 줄도 곧바로 가린다. 쿼리 제거 정규식이 되돌아가며 같은 구간을
    다시 훑으면 줄 길이의 제곱에 비례해 느려지고, 그동안 cloudflared 로그 전달이 멈춘다."""
    started = perf_counter()
    result = dev_tunnel.mask_invite_tokens(line)
    elapsed = perf_counter() - started

    assert result == masked
    assert elapsed < 1


def test_passes_only_allowed_environment_to_cloudflared(fake_bin: Path, tmp_path: Path) -> None:
    """cloudflared 설정 환경 변수(TUNNEL_*)와 앱 비밀 값은 cloudflared에 넘기지 않는다."""
    env_file = tmp_path / "env.json"
    env = _env_with_fake(fake_bin, tmp_path, log=STARTUP_LOG, env_file=str(env_file))
    env |= {
        "TUNNEL_METRICS": "0.0.0.0:2000",
        "TUNNEL_TRANSPORT_LOGLEVEL": "debug",
        "KAKAO_REST_API_KEY": "test-kakao-key",
        "DATABASE_URL": "postgresql+psycopg://vamos:secret@localhost/vamos",
    }

    result = _run_dev_tunnel(env)

    assert result.returncode == 0
    passed = set(json.loads(env_file.read_text(encoding="utf-8")))
    assert {"PATH", "HOME"} <= passed
    assert not {name for name in passed if name.startswith("TUNNEL_")}
    assert not passed & {"KAKAO_REST_API_KEY", "DATABASE_URL", "TEST_DATABASE_URL"}


def _wait_until_gone(pid: int, timeout: float = 10) -> bool:
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        sleep(0.05)
    return False


# SIGHUP은 터미널 없이 실행 스크립트에만 온 경우다(터미널을 닫으면 cloudflared도 함께 받는다).
@pytest.mark.parametrize("stop_signal", [signal.SIGTERM, signal.SIGHUP], ids=["SIGTERM", "SIGHUP"])
def test_stops_cloudflared_on_stop_signal(
    fake_bin: Path, tmp_path: Path, stop_signal: signal.Signals
) -> None:
    """실행 스크립트만 종료 신호로 끝나도 cloudflared가 남아 로컬 서버를 계속 노출하지 않는다."""
    pid_file = tmp_path / "cloudflared.pid"
    env = _env_with_fake(
        fake_bin, tmp_path, log=STARTUP_LOG, shutdown_log="", pid_file=str(pid_file)
    )
    runner = subprocess.Popen(
        [sys.executable, str(SCRIPT)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        start_new_session=True,
    )
    try:
        assert runner.stdout is not None
        for line in runner.stdout:
            if b"PUBLIC_BASE_URL=" in line:
                break
        cloudflared = int(pid_file.read_text(encoding="utf-8"))
        runner.send_signal(stop_signal)
        runner.communicate(timeout=30)
    finally:
        if runner.poll() is None:
            os.killpg(runner.pid, signal.SIGKILL)
            runner.wait()

    assert runner.returncode == 128 + stop_signal
    assert _wait_until_gone(cloudflared), "cloudflared가 실행 스크립트 종료 뒤에도 남아 있다"


def test_ignores_stop_signals_while_stopping(dev_tunnel: ModuleType) -> None:
    """cloudflared를 끝내는 동안 종료 신호가 다시 와도 정리(terminate 뒤 kill)를 끊지 않는다."""
    saved = {stop_signal: signal.getsignal(stop_signal) for stop_signal in dev_tunnel.STOP_SIGNALS}
    try:
        with pytest.raises(SystemExit) as exited:
            dev_tunnel._exit_on_signal(signal.SIGTERM, None)

        assert exited.value.code == 128 + signal.SIGTERM
        for stop_signal in dev_tunnel.STOP_SIGNALS:
            assert signal.getsignal(stop_signal) == signal.SIG_IGN
    finally:
        for stop_signal, handler in saved.items():
            signal.signal(stop_signal, handler)


def test_suppresses_encoded_invite_path_in_tunnel_log(fake_bin: Path, tmp_path: Path) -> None:
    path = "/%69/test-token"
    result = _run_dev_tunnel(_env_with_fake(fake_bin, tmp_path, log=_request_failed(path)))

    assert result.stdout == "[dev_tunnel] 인코딩된 초대 경로가 포함된 로그를 가렸습니다.\n"
    assert not result.stderr


def test_local_server_omits_invite_paths_from_request_logs(db_url: str, db_engine: Engine) -> None:
    # 초대 경로(S-04)는 DB를 조회하므로 마이그레이션한 테스트 DB에 연결한다.
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        fd = listener.fileno()
        with subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "vamos.main:app",
                "--fd",
                str(fd),
                "--no-access-log",
                "--ws",
                "none",
            ],
            cwd=SCRIPT.parent.parent,
            env={**os.environ, "DATABASE_URL": db_url},
            pass_fds=(fd,),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        ) as server:
            http = HTTPConnection("127.0.0.1", port, timeout=10)
            try:
                for method, path in (
                    ("GET", "/health"),
                    ("GET", "/i/test-token"),
                    ("POST", "/v1/invites/test-token/join"),
                ):
                    http.request(method, path)
                    response = http.getresponse()
                    body = response.read()
                    if path == "/health":
                        assert response.status == 200
                        assert json.loads(body) == {"status": "ok"}
                    else:
                        assert 400 <= response.status < 500
                http.request(
                    "GET",
                    "/i/ws-test-token?next=ws-test-query",
                    headers={
                        "Connection": "Upgrade",
                        "Upgrade": "websocket",
                        "Sec-WebSocket-Key": "dGhlIHNhbXBsZSBub25jZQ==",
                        "Sec-WebSocket-Version": "13",
                    },
                )
                response = http.getresponse()
                assert 400 <= response.status < 500
                # 앱이 HTTP 요청으로 처리해 만료 초대 안내 페이지(410)를 준다.
                assert response.status == 410
                assert response.getheader("Content-Type") == "text/html; charset=utf-8"
                response.read()
            finally:
                http.close()
                server.terminate()
                logs, _ = server.communicate(timeout=10)

    assert "Application startup complete" in logs
    assert "test-token" not in logs
    assert "ws-test-query" not in logs
    assert "Unsupported upgrade request." in logs
    assert "GET /health" not in logs


def test_exits_with_cloudflared_exit_code(fake_bin: Path, tmp_path: Path) -> None:
    log = _log(
        "00:01",
        "ERR",
        'failed to request quick Tunnel error="Post \\"https://api.trycloudflare.com/tunnel\\": '
        'dial tcp: lookup api.trycloudflare.com: no such host"',
    )

    result = _run_dev_tunnel(_env_with_fake(fake_bin, tmp_path, log=log, exit_code="1"))

    assert result.returncode == 1
    assert result.stdout == log


def test_explains_missing_cloudflared(tmp_path: Path) -> None:
    result = _run_dev_tunnel(_env(str(tmp_path)))

    assert result.returncode == 1
    assert "cloudflared" in result.stderr
    assert "Traceback" not in result.stderr


def test_stops_with_cloudflared_on_interrupt(fake_bin: Path, tmp_path: Path) -> None:
    shutdown_log = _log("10:00", "INF", "Initiating graceful shutdown due to signal interrupt ...")
    env = _env_with_fake(fake_bin, tmp_path, log=STARTUP_LOG, shutdown_log=shutdown_log)
    runner = subprocess.Popen(
        [sys.executable, str(SCRIPT)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        bufsize=0,
        start_new_session=True,
    )
    try:
        assert runner.stdout is not None
        for line in runner.stdout:
            if b"PUBLIC_BASE_URL=" in line:
                break
        assert runner.poll() is None, "터널이 열린 뒤에도 실행 스크립트가 돌고 있어야 한다"
        # 터미널의 Ctrl+C처럼 실행 스크립트와 cloudflared 모두에 보낸다.
        os.killpg(runner.pid, signal.SIGINT)
        rest, errors = runner.communicate(timeout=30)
    finally:
        if runner.poll() is None:
            os.killpg(runner.pid, signal.SIGKILL)
            runner.wait()

    assert runner.returncode == 0
    assert rest.decode("utf-8").endswith(shutdown_log)
    assert b"Traceback" not in errors
