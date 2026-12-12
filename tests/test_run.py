"""Orchestrator: retry-safe daily runs, backfill dates, and edition validation."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

import pipeline.gemini
import pipeline.run
from pipeline.__main__ import main
from pipeline.models import Edition, Feed
from pipeline.run import reference_time, resolve_date, validate_editions
from tests.conftest import FROZEN_TODAY, FakeLLM, StubFetcher, fixture_feed

TECH_PRESS = Feed(
    name="Tech Press Daily", url="https://techpress.example.com/rss", source_weight=0.8
)


@pytest.fixture
def offline_world(monkeypatch: pytest.MonkeyPatch, data_dir: Path) -> Path:
    """Points the CLI at a temp data dir, fixture feeds and a fake LLM."""
    stub = StubFetcher({TECH_PRESS.url: fixture_feed("tech_press.xml")})
    monkeypatch.setattr(pipeline.run, "EDITIONS_DIR", data_dir / "editions")
    monkeypatch.setattr(pipeline.run, "MEMORY_PATH", data_dir / "memory" / "recent.json")
    monkeypatch.setattr(pipeline.run, "LEDGER_PATH", data_dir / "memory" / "shipped.json")
    monkeypatch.setattr(pipeline.run, "STORY_INDEX_PATH", data_dir / "memory" / "index.json")
    monkeypatch.setattr(pipeline.run, "STATS_PATH", data_dir / "stats.json")
    monkeypatch.setattr(pipeline.run, "load_feeds", lambda: [TECH_PRESS])
    monkeypatch.setattr(pipeline.run, "HttpxFetcher", lambda: stub)
    monkeypatch.setattr(pipeline.gemini, "GeminiClient", FakeLLM)
    return data_dir


def test_run_builds_edition_with_generated_at(offline_world: Path) -> None:
    assert main(["run", "--date", FROZEN_TODAY]) == 0
    edition = Edition.model_validate_json(
        (offline_world / "editions" / f"{FROZEN_TODAY}.json").read_text()
    )
    assert edition.generated_at is not None
    assert edition.generated_at.tzinfo is not None
    assert edition.must_know


def test_run_writes_stats_for_the_how_it_works_page(offline_world: Path) -> None:
    assert main(["run", "--date", FROZEN_TODAY]) == 0
    stats = json.loads((offline_world / "stats.json").read_text())
    edition = Edition.model_validate_json(
        (offline_world / "editions" / f"{FROZEN_TODAY}.json").read_text()
    )
    shipped = len(edition.must_know) + len(edition.continuing)
    shipped += sum(len(items) for items in edition.sections.values())
    assert stats["date"] == FROZEN_TODAY
    assert stats["feeds"] == {"total": 1, "with_items": 1}
    assert stats["articles_in"] >= stats["clusters"] >= stats["after_freshness"]
    assert stats["after_freshness"] >= stats["after_quality"] >= stats["shipped"] == shipped
    assert stats["sources"] >= 1
    assert (offline_world / "memory" / "index.json").exists()


def test_second_run_same_day_is_a_noop(offline_world: Path, monkeypatch) -> None:
    assert main(["run", "--date", FROZEN_TODAY, "--if-missing"]) == 0
    edition_file = offline_world / "editions" / f"{FROZEN_TODAY}.json"
    memory_file = offline_world / "memory" / "recent.json"
    first = (edition_file.read_bytes(), memory_file.read_bytes())

    def must_not_ingest(*_args, **_kwargs):
        raise AssertionError("retry run must not ingest when the edition exists")

    monkeypatch.setattr(pipeline.run, "ingest_all", must_not_ingest)
    assert main(["run", "--date", FROZEN_TODAY, "--if-missing"]) == 0
    assert (edition_file.read_bytes(), memory_file.read_bytes()) == first


def test_backfill_ignores_articles_published_after_that_day(offline_world: Path) -> None:
    # The fixture's stories are from Aug 23-24; Aug 22 has nothing fresh to ship.
    assert main(["run", "--date", "2026-08-22"]) == 1


def test_reference_time_is_end_of_day_for_backfills() -> None:
    now = datetime(2026, 12, 8, 1, 30, tzinfo=UTC)
    assert reference_time("2026-12-08", now) == now
    assert reference_time("2026-12-01", now) == datetime(2026, 12, 1, 23, 59, 59, tzinfo=UTC)


def test_malformed_date_is_rejected() -> None:
    with pytest.raises(ValueError):
        resolve_date("2026-13-40")


def write_edition(directory: Path, name: str, payload: dict) -> Path:
    path = directory / f"{name}.json"
    path.write_text(json.dumps(payload))
    return path


GOOD = {
    "date": "2026-12-08",
    "generated_at": "2026-12-08T01:32:00Z",
    "intro": "One line.",
    "must_know": [],
    "sections": {},
    "continuing": [],
}


def test_validate_accepts_a_good_edition(tmp_path: Path) -> None:
    path = write_edition(tmp_path, "2026-12-08", GOOD)
    assert validate_editions([path]) == []
    assert main(["validate", str(path)]) == 0


@pytest.mark.parametrize(
    "broken",
    [
        {k: v for k, v in GOOD.items() if k != "intro"},
        {**GOOD, "intro": "", "headline": "  "},
        {**GOOD, "must_know": [{"title": "no other fields"}]},
        {**GOOD, "date": "08/12/2026"},
        {**GOOD, "sections": []},
    ],
)
def test_validate_rejects_a_broken_edition(tmp_path: Path, broken: dict) -> None:
    path = write_edition(tmp_path, "2026-12-08", broken)
    assert validate_editions([path])
    assert main(["validate", str(path)]) == 1


def test_validate_rejects_invalid_json_and_mismatched_file_name(tmp_path: Path) -> None:
    garbage = tmp_path / "2026-12-08.json"
    garbage.write_text("{not json")
    renamed = write_edition(tmp_path, "2026-12-09", GOOD)
    problems = validate_editions([garbage, renamed])
    assert len(problems) == 2
    assert "does not match" in problems[1]


def test_every_committed_edition_is_valid() -> None:
    from pipeline.config import EDITIONS_DIR

    paths = sorted(EDITIONS_DIR.glob("*.json"))
    assert paths
    assert validate_editions(paths) == []
