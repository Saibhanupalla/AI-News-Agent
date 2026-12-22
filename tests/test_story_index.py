"""V2 story permalinks and timelines (FT-1, FT-2): the persisted event index."""

import json
from pathlib import Path

from pipeline.edition import build_and_write_edition
from pipeline.freshness import apply_freshness
from pipeline.models import FreshnessLabel, StoryMemory
from pipeline.story_index import (
    StoryIndex,
    index_edition,
    load_story_index,
    rebuild_story_index,
    save_story_index,
)
from tests.conftest import FROZEN_NOW, FROZEN_TODAY, FakeLLM
from tests.test_freshness import make_cluster

WEB_FIXTURES = Path(__file__).parent.parent / "web" / "test" / "fixtures" / "data" / "editions"


def item(cluster_id: str, title: str, urls: list[str], event_key: str = "") -> dict:
    return {
        "cluster_id": cluster_id,
        "event_key": event_key,
        "title": title,
        "summary": f"summary of {title}",
        "topic_ids": ["tools"],
        "story_type": "news",
        "sources": [{"name": "X", "url": url} for url in urls],
    }


def edition(date: str, *items: dict) -> dict:
    return {"date": date, "headline": "h", "must_know": list(items), "sections": {}}


def test_items_with_the_same_event_key_share_one_timeline() -> None:
    index = StoryIndex()
    index_edition(index, edition("2026-09-01", item("a1", "Lab ships model", ["u1"], "lab-model")))
    index_edition(index, edition("2026-09-03", item("b7", "Lab model update", ["u2"], "lab-model")))
    event = index.events["lab-model"]
    assert event.dates == ["2026-09-01", "2026-09-03"]
    assert event.title == "Lab model update"
    assert event.last_summary == "summary of Lab model update"


def test_a_shared_source_url_joins_legacy_items_under_the_first_key() -> None:
    index = StoryIndex()
    index_edition(index, edition("2026-08-24", item("c1", "GPT-6 launches", ["u1"])))
    index_edition(index, edition("2026-08-25", item("c2", "GPT-6 GA", ["u1", "u9"], "gpt6")))
    assert list(index.events) == ["c1"]
    assert index.events["c1"].aliases == ["gpt6"]
    assert index.events["c1"].dates == ["2026-08-24", "2026-08-25"]


def test_web_fixture_editions_index_the_gpt6_story_as_one_event() -> None:
    # The site groups stories with the same rule; web/test/build.test.mjs expects this key.
    index = rebuild_story_index(WEB_FIXTURES)
    event = index.events["77828c37a2298248"]
    assert event.dates == ["2026-08-24", "2026-08-25"]
    assert "openai-gpt6-launch" in event.aliases


def test_index_round_trips_and_is_seeded_from_editions_when_missing(tmp_path: Path) -> None:
    editions_dir = tmp_path / "editions"
    editions_dir.mkdir()
    (editions_dir / "2026-09-01.json").write_text(
        json.dumps(edition("2026-09-01", item("a1", "Lab ships model", ["u1"], "lab-model")))
    )
    seeded = load_story_index(tmp_path / "missing.json", editions_dir)
    assert "lab-model" in seeded.events
    path = tmp_path / "index.json"
    save_story_index(seeded, path)
    assert load_story_index(path).events["lab-model"].dates == ["2026-09-01"]


def test_a_saved_index_catches_up_with_editions_it_never_saw(tmp_path: Path) -> None:
    # E.g. editions another branch's bot published before a merge.
    editions_dir = tmp_path / "editions"
    editions_dir.mkdir()
    first = edition("2026-09-01", item("a1", "Lab ships model", ["u1"], "lab-model"))
    (editions_dir / "2026-09-01.json").write_text(json.dumps(first))
    path = tmp_path / "index.json"
    save_story_index(load_story_index(path, editions_dir), path)
    later = edition("2026-09-04", item("b2", "Lab model gets API", ["u1", "u2"], "lab-api"))
    (editions_dir / "2026-09-04.json").write_text(json.dumps(later))

    caught_up = load_story_index(path, editions_dir)

    assert caught_up.events["lab-model"].dates == ["2026-09-01", "2026-09-04"]
    assert caught_up.events["lab-model"].aliases == ["lab-api"]
    assert caught_up.editions == ["2026-09-01", "2026-09-04"]
    assert caught_up == rebuild_story_index(editions_dir)
    save_story_index(caught_up, path)
    assert load_story_index(path, editions_dir) == caught_up


def test_an_empty_edition_is_recorded_so_it_does_not_force_rebuilds(tmp_path: Path) -> None:
    editions_dir = tmp_path / "editions"
    editions_dir.mkdir()
    (editions_dir / "2026-09-02.json").write_text(json.dumps(edition("2026-09-02")))
    index = load_story_index(tmp_path / "missing.json", editions_dir)
    assert index.editions == ["2026-09-02"]
    assert index.seen_dates() == {"2026-09-02"}


def test_story_from_ten_days_ago_resurfaces_as_a_possible_update() -> None:
    # Beyond the 7-day memory, but inside the index's 30-day window.
    index = StoryIndex()
    index_edition(
        index,
        edition("2026-08-14", item("old1", "EU passes the AI Liability Act", ["u-old"], "eu-ai")),
    )
    cluster = make_cluster("EU passes the AI Liability Act", "https://news.example.com/eu-ai")
    kept, _ = apply_freshness([cluster], StoryMemory(), FROZEN_NOW, story_index=index)
    assert kept[0].freshness == FreshnessLabel.POSSIBLE_UPDATE
    assert kept[0].event_key == "eu-ai"
    assert kept[0].previous_summary == "summary of EU passes the AI Liability Act"


def test_stories_older_than_the_match_window_start_fresh() -> None:
    index = StoryIndex()
    index_edition(
        index,
        edition("2026-06-01", item("old1", "EU passes the AI Liability Act", ["u-old"], "eu-ai")),
    )
    cluster = make_cluster("EU passes the AI Liability Act", "https://news.example.com/eu-ai")
    kept, _ = apply_freshness([cluster], StoryMemory(), FROZEN_NOW, story_index=index)
    assert kept[0].freshness == FreshnessLabel.NEW
    assert kept[0].event_key == ""


def test_writing_an_edition_adds_its_stories_to_the_index(data_dir: Path) -> None:
    cluster = make_cluster("OpenAI launches GPT-6", "https://a.example.com/gpt6")
    index_path = data_dir / "memory" / "story_index.json"
    build_and_write_edition(
        [cluster],
        StoryMemory(),
        FROZEN_TODAY,
        llm=FakeLLM(),
        editions_dir=data_dir / "editions",
        memory_path=data_dir / "memory" / "m.json",
        ledger_path=data_dir / "memory" / "ledger.json",
        story_index_path=index_path,
    )
    events = load_story_index(index_path).events
    [event] = events.values()
    assert event.dates == [FROZEN_TODAY]
    assert event.urls == ["https://a.example.com/gpt6"]
