"""공유 저장·기본 해석 측정 CLI 테스트."""

import importlib
import json
import re
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import urlsplit

import httpx2
import pytest
from fastapi.testclient import TestClient

from vamos.resolver.source_parser import detect_source_type, normalize_url

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "measure_links.py"


@pytest.fixture
def measure_links(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    return importlib.import_module(SCRIPT.stem)


def test_default_dataset_contains_only_synthetic_samples(measure_links: ModuleType) -> None:
    samples = measure_links.default_dataset()
    assert len(samples) == 30
    assert len({normalize_url(sample.url) for sample in samples}) == 30
    assert Counter(
        measure_links.source_group(detect_source_type(sample.url)) for sample in samples
    ) == {"MAP_APP": 5, "BLOG": 10, "INSTAGRAM": 15}
    assert {urlsplit(sample.url).hostname for sample in samples} >= {
        "place.map.kakao.com",
        "map.kakao.com",
        "naver.me",
        "map.naver.com",
        "kko.to",
    }
    for sample in samples:
        url = urlsplit(sample.url)
        assert url.scheme == "https"
        assert url.username is url.password is None
        assert url.query == url.fragment == ""
        assert sample.expected_name.startswith("바모스")
        assert "바모스로" in sample.expected_address
        assert not re.search(
            r"@|01[016789][ -]?\d{3,4}[ -]?\d{4}|[A-Za-z0-9_-]{24,}",
            sample.model_dump_json(),
        )
        if url.hostname in {"blog.naver.com", "www.instagram.com"}:
            assert re.fullmatch(r"/(?:p/)?vamos-fixture[-/]\d+/?", url.path)


def test_p95_uses_nearest_rank(measure_links: ModuleType) -> None:
    assert measure_links.p95_ms([7.25]) == 7.25
    assert measure_links.p95_ms(list(range(30, 0, -1))) == 29


def test_top_five_matches_by_place_id_or_name_and_address(measure_links: ModuleType) -> None:
    sample = measure_links.default_dataset()[0]
    place = measure_links.fake_suggestion(sample)
    other = place.model_copy(update={"provider_place_id": "other", "road_address": "다른 주소"})
    assert measure_links.in_top_five(sample, [other] * 4 + [place])
    assert not measure_links.in_top_five(sample, [other] * 5 + [place])
    assert not measure_links.in_top_five(sample, [])
    assert not measure_links.in_top_five(
        sample, [place.model_copy(update={"provider_place_id": "other"})]
    )
    without_id = sample.model_copy(update={"expected_place_id": None})
    assert measure_links.in_top_five(without_id, [place])
    assert not measure_links.in_top_five(without_id, [other])


def test_report_aggregates_matches_and_p95(measure_links: ModuleType) -> None:
    measurements = [
        measure_links.Measurement("MAP_APP", True, 1.0, 10.0),
        measure_links.Measurement("MAP_APP", False, 2.0, 20.0),
        measure_links.Measurement("BLOG", False, 3.0, 30.0),
        measure_links.Measurement("INSTAGRAM", True, 4.0, 40.0),
    ]
    report = measure_links.render_report(measurements, "fake")
    assert "| 출처 | 적중/표본 | Top-5 match rate | 목표 |" in report
    assert "| 전체 | 2/4 | 50.0% | — |" in report
    assert "| MAP_APP | 1/2 | 50.0% | 90% |" in report
    assert "| BLOG | 0/1 | 0.0% | 70% |" in report
    assert "| INSTAGRAM | 1/1 | 100.0% | 50% |" in report
    assert "| 공유 저장 | 4.00 | 2,000 |" in report
    assert "| 기본 해석 | 40.00 | 5,000 |" in report
    assert "경고:" in report


def test_report_warns_about_wrong_source_counts_even_with_30_samples(
    measure_links: ModuleType,
) -> None:
    measurements = [
        measure_links.Measurement(source, True, 1.0, 1.0)
        for source, count in [("MAP_APP", 4), ("BLOG", 11), ("INSTAGRAM", 15)]
        for _ in range(count)
    ]
    assert "경고:" in measure_links.render_report(measurements, "fake")


def test_fake_measures_all_samples_through_fastapi(
    measure_links: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requests: list[tuple[str, int, str]] = []
    original_post = TestClient.post

    def record_post(client: TestClient, url: str, **kwargs: Any) -> httpx2.Response:
        response = original_post(client, url, **kwargs)
        if url.endswith(("/shares", "/resolve")):
            requests.append((url, response.status_code, response.json()["share_id"]))
        return response

    monkeypatch.setattr(TestClient, "post", record_post)
    monkeypatch.setenv("LINK_FETCHER", "http")
    monkeypatch.setenv("PLACE_SEARCH_PROVIDER", "kakao")
    monkeypatch.setenv("DATABASE_URL", "unused")
    monkeypatch.delenv("KAKAO_REST_API_KEY", raising=False)
    output = tmp_path / "report.md"
    assert measure_links.main(["--mode", "fake", "--output", str(output)]) == 0

    assert len(requests) == 60
    assert len({share_id for _, _, share_id in requests}) == 30
    for saved, resolved in zip(requests[::2], requests[1::2], strict=True):
        path, status, share_id = saved
        assert re.fullmatch(r"/v1/trips/[^/]+/shares", path)
        assert status == 201
        assert resolved == (f"/v1/shares/{share_id}/resolve", 200, share_id)
    report = output.read_text(encoding="utf-8")
    assert "오프라인" in report
    assert "경고:" not in report
    for group, count in [("전체", 30), ("MAP_APP", 5), ("BLOG", 10), ("INSTAGRAM", 15)]:
        assert f"| {group} | {count}/{count} | 100.0% |" in report
    assert re.search(r"\| 공유 저장 \| \d+\.\d{2} \| 2,000 \|", report)
    assert re.search(r"\| 기본 해석 \| \d+\.\d{2} \| 5,000 \|", report)


@pytest.mark.parametrize(
    ("endpoint", "failure"),
    [
        ("/shares", "status"),
        ("/resolve", "status"),
        ("/resolve", "exception"),
        ("/resolve", "body"),
    ],
)
def test_batch_reports_failed_sample_and_continues(
    measure_links: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    endpoint: str,
    failure: str,
) -> None:
    original_post = TestClient.post
    original_post_count = 0

    def fail_first_sample(client: TestClient, url: str, **kwargs: Any) -> httpx2.Response:
        nonlocal original_post_count
        if url.endswith(endpoint):
            original_post_count += 1
            if original_post_count == 1:
                if failure == "exception":
                    raise RuntimeError("sample response failed")
                if failure == "body":
                    return httpx2.Response(200, json={})
                return httpx2.Response(500)
        return original_post(client, url, **kwargs)

    monkeypatch.setattr(TestClient, "post", fail_first_sample)
    output = tmp_path / "report.md"
    assert measure_links.main(["--output", str(output)]) == 0
    assert original_post_count == 30
    report = output.read_text(encoding="utf-8")
    assert "오류 1건" in report
    assert "| 전체 | 29/30 | 96.7% |" in report
    assert "| MAP_APP | 4/5 | 80.0% |" in report
    assert "| INSTAGRAM | 15/15 | 100.0% |" in report


def test_report_excludes_failed_samples_from_p95(measure_links: ModuleType) -> None:
    failed = measure_links.Measurement("MAP_APP", False, 500.0, None)
    assert "| 공유 저장 | — | 2,000 |" in measure_links.render_report([failed], "fake")
    succeeded = measure_links.Measurement("MAP_APP", True, 2.0, 3.0)
    report = measure_links.render_report([failed, succeeded], "fake")
    assert "| 공유 저장 | 2.00 | 2,000 |" in report
    assert "| 기본 해석 | 3.00 | 5,000 |" in report


def test_measure_uses_system_temp_directory(
    measure_links: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    directories: list[Path] = []

    def record_directory(*args: Any, **kwargs: Any) -> tempfile.TemporaryDirectory[str]:
        directory = tempfile.TemporaryDirectory(*args, **kwargs)
        directories.append(Path(directory.name))
        return directory

    monkeypatch.setattr(measure_links, "TemporaryDirectory", record_directory)
    measure_links.measure(measure_links.default_dataset()[:1], "fake")
    assert len(directories) == 1
    assert directories[0].parent == tmp_path
    assert not directories[0].exists()


def test_cli_accepts_json_dataset_and_defaults_to_fake_stdout(
    measure_links: ModuleType, tmp_path: Path
) -> None:
    path = tmp_path / "links.json"
    sample = measure_links.default_dataset()[5]
    path.write_text(json.dumps([sample.model_dump()], ensure_ascii=False), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--dataset", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert "| BLOG | 1/1 | 100.0% |" in result.stdout


def test_fake_measures_same_url_independently_in_each_region(
    measure_links: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    url = "https://travel.example.com/vamos-fixture/1"  # 메타데이터를 조회하는 일반 웹 링크
    samples = [
        {
            "url": url,
            "region_code": "BUSAN",
            "expected_name": "바모스커피 해운대점",
            "expected_address": "부산광역시 해운대구 바모스로 1",
        },
        {
            "url": url,
            "region_code": "SEOUL",
            "expected_name": "바모스국밥 해운대점",
            "expected_address": "서울특별시 종로구 바모스로 2",
        },
    ]
    path = tmp_path / "links.json"
    path.write_text(json.dumps(samples, ensure_ascii=False), encoding="utf-8")

    assert measure_links.main(["--mode", "fake", "--dataset", str(path)]) == 0
    assert "| 전체 | 2/2 | 100.0% |" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("field", "value", "location"),
    [
        ("expected_place_id", ["private-input"], "expected_place_id"),
        ("private-input", 1, "unknown field"),
    ],
)
def test_invalid_dataset_reports_location_without_input(
    measure_links: ModuleType,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    field: str,
    value: object,
    location: str,
) -> None:
    path = tmp_path / "links.json"
    samples = [sample.model_dump() for sample in measure_links.default_dataset()[:12]]
    samples[-1][field] = value
    path.write_text(json.dumps(samples), encoding="utf-8")

    assert measure_links.main(["--dataset", str(path)]) == 1
    output = capsys.readouterr()
    assert not output.out
    assert output.err.count("\n") == 1
    assert f"item 12: {location}" in output.err
    assert "private-input" not in output.err


@pytest.mark.parametrize("key", [None, " "])
def test_live_cli_requires_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str | None
) -> None:
    if key is None:
        monkeypatch.delenv("KAKAO_REST_API_KEY", raising=False)
    else:
        monkeypatch.setenv("KAKAO_REST_API_KEY", key)
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--mode", "live"],
        capture_output=True,
        text=True,
        cwd=tmp_path,
        check=False,
    )
    assert result.returncode != 0
    assert not result.stdout
    assert "KAKAO_REST_API_KEY" in result.stderr
    assert "Traceback" not in result.stderr


def test_live_cli_requires_dataset(
    measure_links: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def unexpected_measure(*args: object) -> None:
        pytest.fail("live mode must exit before starting a measurement")

    monkeypatch.setenv("KAKAO_REST_API_KEY", "unused-test-key")
    monkeypatch.setattr(measure_links, "measure", unexpected_measure)
    assert measure_links.main(["--mode", "live"]) == 2
    output = capsys.readouterr()
    assert not output.out
    assert output.err == "--dataset is required for --mode live\n"
