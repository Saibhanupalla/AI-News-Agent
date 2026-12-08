"""Pipeline orchestrator: ingest -> cluster -> freshness -> quality -> LLM -> edition."""

import argparse
import json
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import ValidationError

from pipeline.cluster import cluster_articles
from pipeline.config import EDITIONS_DIR, LEDGER_PATH, MEMORY_PATH, RAW_DIR, load_feeds
from pipeline.edition import MAX_STORIES_PER_SOURCE
from pipeline.freshness import apply_freshness
from pipeline.http import HttpxFetcher
from pipeline.ingest import ingest_all
from pipeline.memory import load_ledger, load_memory, prune_memory
from pipeline.models import Article, Edition
from pipeline.quality import FeedHealth, apply_quality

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
        articles = ingest_all(load_feeds(), HttpxFetcher(), now=now)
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
        fresh, fresh_drops = apply_freshness(clusters, memory, now, ledger=ledger)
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

        from pipeline.edition import build_and_write_edition

        edition_path = build_and_write_edition(
            survivors,
            memory,
            date,
            editions_dir=editions_dir,
            memory_path=MEMORY_PATH,
            ledger_path=LEDGER_PATH,
            now=real_now,
        )
        print(f"wrote edition to {edition_path}")
        return 0

    return 1
