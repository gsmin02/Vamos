"""Q-03 공유 저장·기본 해석 측정. server에서 uv run python scripts/measure_links.py로 실행한다."""

import argparse
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from math import ceil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from typing import Annotated, Literal
from unittest.mock import patch
from uuid import uuid4

import httpx2
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import (
    BaseModel,
    ConfigDict,
    StringConstraints,
    TypeAdapter,
    ValidationError,
    field_validator,
)
from sqlalchemy.engine import URL

from vamos.adapters.cache import TTLCache
from vamos.adapters.fake_place_search import FAKE_PLACES, FakePlaceSearchProvider
from vamos.adapters.place_search import MAX_RESULTS, PlaceSuggestion
from vamos.api.shares import (
    ResolveResult,
    SavedShare,
    ShareText,
    get_link_fetcher,
    get_place_search,
)
from vamos.api.trips import TripCreated
from vamos.core.rate_limit import USER_REQUESTS_PER_MINUTE
from vamos.core.regions import REGIONS
from vamos.main import create_app
from vamos.repositories import db
from vamos.repositories.models import SourceType
from vamos.resolver.link_fetcher import LinkMetadata
from vamos.resolver.source_parser import (
    InvalidUrlError,
    detect_source_type,
    normalize_url,
    validate_url,
)

SERVER_DIR = Path(__file__).resolve().parents[1]
Mode = Literal["fake", "live"]
NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
EXPECTED_COUNTS = {"MAP_APP": 5, "BLOG": 10, "INSTAGRAM": 15}
MATCH_RATE_TARGETS = {"MAP_APP": "90%", "BLOG": "70%", "INSTAGRAM": "50%"}


class LinkSample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str
    expected_name: NonEmpty
    expected_address: NonEmpty
    expected_place_id: NonEmpty | None = None
    region_code: str = "BUSAN"
    text: ShareText | None = None

    @field_validator("url")
    @classmethod
    def check_url(cls, value: str) -> str:
        try:
            return validate_url(value)
        except InvalidUrlError as exc:
            raise ValueError("Expected an HTTP(S) URL") from exc

    @field_validator("region_code")
    @classmethod
    def check_region(cls, value: str) -> str:
        if value not in REGIONS:
            raise ValueError("Expected a supported travel region code")
        return value


@dataclass(frozen=True)
class Measurement:
    source: str
    matched: bool
    save_ms: float | None
    resolve_ms: float | None


class MeasurementError(Exception):
    """CLI에 표시해도 입력 원문이나 비밀값이 드러나지 않는 오류."""


@dataclass(frozen=True)
class FakeLinkFetcher:
    name: str

    def fetch(self, url: str) -> LinkMetadata:
        return LinkMetadata(title="바모스 측정 예시", description=f"📍{self.name}")


def default_dataset() -> list[LinkSample]:
    """서비스별 URL 구조를 따르는 합성 표본. 계정명·게시물·단축 링크 식별자도 합성이다."""
    maps = (
        ("https://place.map.kakao.com/910001", "910001"),
        ("https://map.kakao.com/link/map/910002", "910002"),
        ("https://naver.me/fixture-map", None),
        ("https://map.naver.com/p/entry/place/910004", None),
        ("https://kko.to/fixture-map", None),
    )
    samples = []
    for (url, place_id), place in zip(maps, FAKE_PLACES[:5], strict=True):
        address = place.road_address or place.address or ""
        # 단축 카카오 링크는 메타데이터에서 단서를 읽는 경로를 실행한다.
        text = None if url.startswith("https://kko.to/") else f"{place.name}\n{address}\n{url}"
        samples.append(
            LinkSample(
                url=url,
                expected_name=place.name,
                expected_address=address,
                expected_place_id=place_id,
                text=text,
            )
        )

    for pattern, count, has_caption in (
        ("https://blog.naver.com/vamos-fixture/{}", 10, False),
        ("https://www.instagram.com/p/vamos-fixture-{}/", 15, True),
    ):
        for index in range(count):
            place = FAKE_PLACES[index % 5]
            samples.append(
                LinkSample(
                    url=pattern.format(index + 1),
                    expected_name=place.name,
                    expected_address=place.road_address or place.address or "",
                    # 인스타그램은 메타데이터를 조회하지 않아 캡션에서 단서를 찾는다(D51).
                    text=f"📍{place.name}" if has_caption else None,
                )
            )
    return samples


def load_dataset(path: Path) -> list[LinkSample]:
    error_message = "Cannot read --dataset as a JSON array of valid link samples"
    try:
        samples = TypeAdapter(list[LinkSample]).validate_json(path.read_bytes())
    except OSError as exc:
        raise MeasurementError(error_message) from exc
    except ValidationError as exc:
        location = exc.errors(include_input=False)[0]["loc"]
        if location and isinstance(location[0], int):
            error_message += f" (item {location[0] + 1}"
            if len(location) > 1:
                field = location[1] if location[1] in LinkSample.model_fields else "unknown field"
                error_message += f": {field}"
            error_message += ")"
        raise MeasurementError(error_message) from exc
    if not samples:
        raise MeasurementError("--dataset must contain at least one link sample")
    if len({(item.region_code, normalize_url(item.url)) for item in samples}) != len(samples):
        raise MeasurementError("--dataset has duplicate normalized URLs within a region")
    return samples


def source_group(source: SourceType) -> str:
    if source in (SourceType.KAKAO_MAP, SourceType.NAVER_MAP):
        return "MAP_APP"
    if source == SourceType.NAVER_BLOG:
        return "BLOG"
    return source.value


def _compact(value: str | None) -> str:
    return "".join((value or "").split()).casefold()


def in_top_five(sample: LinkSample, suggestions: Sequence[PlaceSuggestion]) -> bool:
    for place in suggestions[:MAX_RESULTS]:
        if sample.expected_place_id is not None:
            if place.provider_place_id == sample.expected_place_id:
                return True
        elif _compact(place.name) == _compact(sample.expected_name) and _compact(
            sample.expected_address
        ) in (_compact(place.address), _compact(place.road_address)):
            return True
    return False


def fake_suggestion(sample: LinkSample) -> PlaceSuggestion:
    rect = REGIONS[sample.region_code].rect
    assert rect is not None
    return PlaceSuggestion(
        provider_place_id=sample.expected_place_id or "fixture",
        name=sample.expected_name,
        address=None,
        road_address=sample.expected_address,
        lat=(rect.min_lat + rect.max_lat) / 2,
        lng=(rect.min_lng + rect.max_lng) / 2,
        category_group_code=None,
        place_url=None,
    )


def _install_fake_adapters(app: FastAPI, sample: LinkSample) -> None:
    search = FakePlaceSearchProvider([fake_suggestion(sample)])
    fetcher = FakeLinkFetcher(sample.expected_name)
    app.dependency_overrides[get_place_search] = lambda: search
    app.dependency_overrides[get_link_fetcher] = lambda: fetcher


def _post(
    client: TestClient,
    path: str,
    expected_status: int,
    label: str,
    *,
    headers: dict[str, str] | None = None,
    json: dict[str, str | None] | None = None,
) -> tuple[httpx2.Response, float]:
    start = perf_counter_ns()
    response = client.post(path, headers=headers, json=json)
    elapsed_ms = (perf_counter_ns() - start) / 1_000_000
    if response.status_code != expected_status:
        raise MeasurementError(
            f"{label} returned HTTP {response.status_code}, expected {expected_status}"
        )
    return response, elapsed_ms


def measure(samples: Sequence[LinkSample], mode: Mode) -> list[Measurement]:
    provider, fetcher = ("fake", "fake") if mode == "fake" else ("kakao", "http")
    with TemporaryDirectory(prefix="measure-links-") as directory:
        url = URL.create("sqlite", database=str(Path(directory) / "measure.db")).render_as_string()
        config = Config()
        config.set_main_option("script_location", str(SERVER_DIR / "alembic"))
        config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
        command.upgrade(config, "head")
        engine = db.create_db_engine(url)
        try:
            with (
                patch.object(db, "get_engine", return_value=engine),
                patch.dict(os.environ, PLACE_SEARCH_PROVIDER=provider, LINK_FETCHER=fetcher),
            ):
                return _measure_samples(samples, mode)
        finally:
            engine.dispose()


def _measure_samples(samples: Sequence[LinkSample], mode: Mode) -> list[Measurement]:
    app = create_app()
    results = []
    with TestClient(app) as client:
        for index, sample in enumerate(samples, 1):
            app.state.link_metadata_cache = TTLCache()
            app.state.place_search_cache = TTLCache()
            # 임시 DB의 측정용 사용자도 실제 API의 사용자별 한도를 지킨다(Q-01).
            if (index - 1) % USER_REQUESTS_PER_MINUTE == 0:
                device, _ = _post(client, "/v1/devices", 201, "Device registration")
                headers = {"Authorization": f"Bearer {device.json()['device_token']}"}
                trip_ids = {}
            region_code = sample.region_code
            if region_code not in trip_ids:
                response, _ = _post(
                    client,
                    "/v1/trips",
                    201,
                    "Trip creation",
                    headers=headers,
                    json={
                        "name": "링크 측정",
                        "region_code": region_code,
                        "region_name": REGIONS[region_code].name,
                        "nickname": "측정용",
                    },
                )
                trip = TripCreated.model_validate_json(response.content, by_name=True).trip
                trip_ids[region_code] = trip.trip_id
            source = detect_source_type(sample.url)
            save_ms = None
            try:
                if mode == "fake":
                    _install_fake_adapters(app, sample)

                saved, save_ms = _post(
                    client,
                    f"/v1/trips/{trip_ids[sample.region_code]}/shares",
                    201,
                    f"Sample {index} share",
                    headers=headers,
                    json={
                        "client_request_id": str(uuid4()),
                        "url": sample.url,
                        "text": sample.text,
                    },
                )
                share = SavedShare.model_validate_json(saved.content)
                source = share.source_type
                resolved, resolve_ms = _post(
                    client,
                    f"/v1/shares/{share.share_id}/resolve",
                    200,
                    f"Sample {index} resolve",
                    headers=headers,
                )
                result = ResolveResult.model_validate_json(resolved.content)
                source = result.source_type
                matched = in_top_five(sample, result.suggestions)
            except Exception:
                # TestClient가 서버 예외를 다시 던져도 이 표본만 미스로 기록한다.
                results.append(Measurement(source_group(source), False, save_ms, None))
            else:
                results.append(Measurement(source_group(source), matched, save_ms, resolve_ms))
    return results


def p95_ms(values: Sequence[float]) -> float:
    """Nearest rank. 정렬한 값 중 ceil(0.95 × 표본 수)번째 값이다."""
    return sorted(values)[ceil(0.95 * len(values)) - 1]


def render_report(results: Sequence[Measurement], mode: Mode) -> str:
    groups: dict[str, list[Measurement]] = {}
    for result in results:
        groups.setdefault(result.source, []).append(result)
    successful = [result for result in results if result.resolve_ms is not None]
    error_count = len(results) - len(successful)
    description = (
        "오프라인 파이프라인 드라이런입니다. 매칭률은 합성 응답을 기준으로 계산했으며 "
        "지연에는 외부 API와 네트워크가 포함되지 않습니다."
        if mode == "fake"
        else "실제 링크 조회와 Kakao Local을 사용한 서버 내부 순차 측정입니다."
    )
    lines = [
        "# 링크 테스트 세트 측정",
        "",
        f"실행 모드 `{mode}` · 표본 {len(results)}건 측정 · 오류 {error_count}건",
        "",
        description,
        "",
    ]
    if {source: len(group) for source, group in groups.items()} != EXPECTED_COUNTS:
        lines.extend(
            ["경고: 데이터셋 구성이 30건(지도 앱 5, 블로그 10, 인스타그램 15)과 다릅니다.", ""]
        )
    lines.extend(["| 출처 | 적중/표본 | Top-5 match rate | 목표 |", "| --- | ---: | ---: | ---: |"])
    for source, group in [("전체", results), *groups.items()]:
        matches = sum(result.matched for result in group)
        target = MATCH_RATE_TARGETS.get(source, "—")
        lines.append(
            f"| {source} | {matches}/{len(group)} | {matches / len(group):.1%} | {target} |"
        )
    lines.extend(
        [
            "",
            "오류 표본은 매칭률에 미스로 집계하며, 저장·해석 p95에서는 모두 제외합니다.",
            "",
            "| 엔드포인트 | p95 (ms) | 목표 (ms) |",
            "| --- | ---: | ---: |",
        ]
    )
    for endpoint, values, target_ms in (
        (
            "공유 저장",
            [result.save_ms for result in successful if result.save_ms is not None],
            "2,000",
        ),
        (
            "기본 해석",
            [result.resolve_ms for result in successful if result.resolve_ms is not None],
            "5,000",
        ),
    ):
        latency = f"{p95_ms(values):.2f}" if values else "—"
        lines.append(f"| {endpoint} | {latency} | {target_ms} |")
    lines.append("")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("fake", "live"), default="fake")
    parser.add_argument(
        "--dataset", type=Path, help="JSON array of link samples (required in live mode)"
    )
    parser.add_argument("--output", type=Path, help="Markdown path (default: stdout)")
    args = parser.parse_args(argv)

    if args.mode == "live" and not os.environ.get("KAKAO_REST_API_KEY", "").strip():
        print("KAKAO_REST_API_KEY is required in the environment for --mode live", file=sys.stderr)
        return 2
    if args.mode == "live" and args.dataset is None:
        print("--dataset is required for --mode live", file=sys.stderr)
        return 2

    try:
        samples = load_dataset(args.dataset) if args.dataset is not None else default_dataset()
        report = render_report(measure(samples, args.mode), args.mode)
    except MeasurementError as exc:
        print(f"Measurement failed: {exc}", file=sys.stderr)
        return 1
    except ValidationError:
        print("Measurement failed: unexpected server response", file=sys.stderr)
        return 1

    if args.output is None:
        print(report, end="")
    else:
        try:
            args.output.write_text(report, encoding="utf-8")
        except OSError:
            print("Cannot write the Markdown report to --output", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
