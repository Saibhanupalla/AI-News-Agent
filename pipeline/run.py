"""Pipeline orchestrator: ingest -> cluster -> freshness -> quality -> LLM -> edition."""

import argparse
import json
import logging
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from pipeline.cluster import cluster_articles
from pipeline.config import (
    EDITIONS_DIR,
    LEDGER_PATH,
    MEMORY_PATH,
    RAW_DIR,
    STATS_PATH,
    STORY_INDEX_PATH,
    load_feeds,
)
from pipeline.edition import MAX_STORIES_PER_SOURCE
from pipeline.freshness import apply_freshness
from pipeline.http import HttpxFetcher
from pipeline.ingest import ingest_all
from pipeline.memory import load_ledger, load_memory, prune_memory
from pipeline.models import Article, DropReason, Edition, EditionItem
from pipeline.quality import FeedHealth, apply_quality
from pipeline.story_index import load_story_index

logger = logging.getLogger(__name__)


def resolve_date(raw: str) -> str:
    if raw == "today":
        return datetime.now(UTC).strftime("%Y-%m-%d")
    datetime.strptime(raw, "%Y-%m-%d")  # raises ValueError on a malformed date
    return raw


def reference_time(date: str, now: datetime) -> datetime:
    """The moment the gates judge freshness against: now, or end of day for a backfill."""
    day_start = datetime.strptime(date, "%Y-%m-%d").replace(tzinfo=UTC)
    return min(now, day_start + timedelta(days=1) - timedelta(seconds=1))


def write_articles(articles: list[Article], date: str, raw_dir: Path = RAW_DIR) -> Path:
    raw_dir.mkdir(parents=True, exist_ok=True)
    out = raw_dir / f"{date}.json"
    payload = [a.model_dump(mode="json") for a in articles]
    out.write_text(json.dumps(payload, indent=2))
    return out


def validate_editions(paths: list[Path]) -> list[str]:
    """Schema-check edition files. Returns one human-readable problem per bad file."""
    problems = []
    for path in paths:
        try:
            edition = Edition.model_validate_json(path.read_text())
        except (OSError, ValidationError, ValueError) as exc:
            problems.append(f"{path}: {exc}")
            continue
        if edition.date != path.stem:
            problems.append(f"{path}: date {edition.date!r} does not match the file name")
    return problems


def edition_items(edition: Edition) -> list[EditionItem]:
    items = [*edition.must_know, *edition.continuing]
    for section in edition.sections.values():
        items.extend(section)
    return items


def run_stats(
    edition: Edition,
    *,
    feeds_total: int,
    feeds_with_items: int,
    articles: int,
    clusters: int,
    after_freshness: int,
    after_quality: int,
    drops: list[DropReason],
    models: list[str],
) -> dict[str, Any]:
    """Numbers for the site's "How this works" page, from the run that wrote `edition`."""
    items = edition_items(edition)
    publishers = {s["name"] for item in items for s in item.sources}
    return {
        "date": edition.date,
        "generated_at": edition.generated_at.isoformat() if edition.generated_at else None,
        "feeds": {"total": feeds_total, "with_items": feeds_with_items},
        "articles_in": articles,
        "clusters": clusters,
        "after_freshness": after_freshness,
        "after_quality": after_quality,
        "shipped": len(items),
        "sources": len(publishers),
        "dropped": dict(sorted(Counter(reason.value for reason in drops).items())),
        "models": models,
    }


def write_stats(stats: dict[str, Any], path: Path = STATS_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(stats, indent=2) + "\n")


def run_command(args: argparse.Namespace) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    if args.command == "validate":
        paths = [Path(p) for p in args.paths] or sorted(EDITIONS_DIR.glob("*.json"))
        problems = validate_editions(paths)
        for problem in problems:
            print(f"INVALID {problem}")
        print(f"validated {len(paths)} edition(s), {len(problems)} invalid")
        return 1 if problems else 0

    date = resolve_date(args.date)

    if args.command == "ingest":
        articles = ingest_all(load_feeds(), HttpxFetcher())
        out = write_articles(articles, date)
        print(f"wrote {len(articles)} articles to {out}")
        return 0

    if args.command == "run":
        editions_dir = EDITIONS_DIR
        if getattr(args, "if_missing", False) and (editions_dir / f"{date}.json").exists():
            print(f"edition for {date} already exists; nothing to do")
            return 0

        real_now = datetime.now(UTC)
        now = reference_time(date, real_now)
        feeds = load_feeds()
        articles = ingest_all(feeds, HttpxFetcher(), now=now)
        if now < real_now:
            # Backfill: today's articles did not exist on that day.
            articles = [a for a in articles if a.published_at is None or a.published_at <= now]
        if not articles:
            # Every feed failed. Fail hard so the cron run alerts instead of
            # silently publishing an empty edition.
            logger.error("zero articles ingested; aborting the day")
            return 1
        clusters = cluster_articles(articles)
        logger.info("clustered %d articles into %d clusters", len(articles), len(clusters))

        memory = prune_memory(load_memory(MEMORY_PATH), date)
        ledger = load_ledger(LEDGER_PATH, EDITIONS_DIR)
        story_index = load_story_index(STORY_INDEX_PATH, EDITIONS_DIR)
        fresh, fresh_drops = apply_freshness(
            clusters, memory, now, ledger=ledger, story_index=story_index
        )
        logger.info("freshness kept %d, dropped %d", len(fresh), len(fresh_drops))

        health = FeedHealth()
        # Twice the edition cap: the LLM still drops some, and the final cap applies later.
        survivors, quality_drops = apply_quality(
            fresh, health=health, max_per_source=2 * MAX_STORIES_PER_SOURCE
        )
        logger.info("quality kept %d, dropped %d", len(survivors), len(quality_drops))
        logger.info("feed health: %s", json.dumps(health.as_dict(), indent=2))

        if getattr(args, "no_llm", False):
            print(f"[no-llm] {len(survivors)} clusters survive the gates for {date}:")
            for cluster in survivors:
                label = cluster.freshness.value
                topics = ",".join(cluster.topic_ids)
                print(f"  [{label}] ({topics}) {cluster.title}  <{len(cluster.sources)} src>")
            return 0

        from pipeline import gemini
        from pipeline.edition import build_and_write_edition

        llm = gemini.GeminiClient()
        edition_path = build_and_write_edition(
            survivors,
            memory,
            date,
            llm=llm,
            editions_dir=editions_dir,
            memory_path=MEMORY_PATH,
            ledger_path=LEDGER_PATH,
            now=real_now,
            story_index_path=STORY_INDEX_PATH,
        )
        edition = Edition.model_validate_json(edition_path.read_text())
        stats = run_stats(
            edition,
            feeds_total=len(feeds),
            feeds_with_items=len({a.source for a in articles}),
            articles=len(articles),
            clusters=len(clusters),
            after_freshness=len(fresh),
            after_quality=len(survivors),
            drops=[reason for _c, reason in fresh_drops + quality_drops],
            models=list(dict.fromkeys(getattr(llm, "models_used", []))),
        )
        write_stats(stats, STATS_PATH)
        print(f"wrote edition to {edition_path}")
        return 0

    return 1
