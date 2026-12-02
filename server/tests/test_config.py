from pathlib import Path

from vamos.core.config import Settings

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
