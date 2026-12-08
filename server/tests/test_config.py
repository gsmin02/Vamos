from pathlib import Path

import pytest
from pydantic import ValidationError

from vamos.core.config import Settings, get_settings

ENV_EXAMPLE = Path(__file__).resolve().parents[1] / ".env.example"


def _active_keys(path: Path) -> set[str]:
    keys = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            keys.add(stripped.split("=", 1)[0])
    return keys


def test_env_example_lists_every_setting() -> None:
    expected = {name.upper() for name in Settings.model_fields}

    assert _active_keys(ENV_EXAMPLE) == expected


@pytest.mark.parametrize(
    ("value", "normalized"),
    [
        ("http://localhost:8000", "http://localhost:8000"),
        ("https://vamos.example.com/", "https://vamos.example.com"),
        (" https://abc.trycloudflare.com/vamos/ \n", "https://abc.trycloudflare.com/vamos"),
    ],
)
def test_public_base_url_is_normalized(
    monkeypatch: pytest.MonkeyPatch, value: str, normalized: str
) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", value)

    assert Settings().public_base_url == normalized


@pytest.mark.parametrize(
    "value",
    [
        "",
        "vamos.example.com",
        "ftp://vamos.example.com",
        "https://",
        "https://vamos example.com",
        "https://vamos.example.com/\ti",
        # 초대 경로(/i/{token})를 뒤에 붙이므로 쿼리·프래그먼트가 있으면 토큰이 경로를 벗어난다.
        "https://vamos.example.com?x=1",
        "https://vamos.example.com/?",
        "https://vamos.example.com#frag",
        # 사용자 정보는 모든 초대 링크에 노출된다.
        "https://user:pass@vamos.example.com",
        "https://user@vamos.example.com",
        "http://:8000",
        "https://vamos.example.com:99999",
        "https://vamos.example.com:0",
        "https://vamos.example.com:abc",
        "https://vamos.example.com/\x1b[31m",
        "https://vamos.example.com/\x7f",
    ],
)
def test_public_base_url_must_be_http_url(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("PUBLIC_BASE_URL", value)

    with pytest.raises(ValidationError, match="public_base_url"):
        Settings()


def test_link_fetcher_defaults_to_fake(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LINK_FETCHER", raising=False)

    assert Settings().link_fetcher == "fake"


def test_link_fetcher_accepts_only_fake_or_http(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LINK_FETCHER", "https")

    with pytest.raises(ValidationError, match="link_fetcher"):
        Settings()


def test_settings_are_loaded_once(monkeypatch: pytest.MonkeyPatch) -> None:
    first = get_settings()
    monkeypatch.setenv("PUBLIC_BASE_URL", "https://changed.example.com")

    assert get_settings() is first
    get_settings.cache_clear()
    assert get_settings().public_base_url == "https://changed.example.com"
