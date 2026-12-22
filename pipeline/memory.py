"""Story memory.

Two stores: a rolling 7-day memory of events (for update detection), and a permanent
ledger of every URL ever shipped, so an old post resurfacing in a feed never reships.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path

from pipeline.models import Cluster, MemoryEntry, StoryMemory

RETENTION_DAYS = 7


def load_memory(path: Path) -> StoryMemory:
    if not path.exists():
        return StoryMemory()
    return StoryMemory.model_validate_json(path.read_text())


def save_memory(memory: StoryMemory, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(memory.model_dump_json(indent=2))


def prune_memory(memory: StoryMemory, today: str) -> StoryMemory:
    cutoff = datetime.strptime(today, "%Y-%m-%d") - timedelta(days=RETENTION_DAYS)
    kept = [
        entry
        for entry in memory.entries
        if datetime.strptime(entry.last_shipped, "%Y-%m-%d") > cutoff
    ]
    return StoryMemory(entries=kept)


def record_shipped(
    memory: StoryMemory,
    clusters: list[Cluster],
    today: str,
    must_know_ids: set[str] | None = None,
) -> StoryMemory:
    """Append today's shipped clusters, updating entries that share an event_key."""
    must_know_ids = must_know_ids or set()
    by_event = {entry.event_key: entry for entry in memory.entries}

    for cluster in clusters:
        event_key = cluster.event_key or cluster.cluster_id
        existing = by_event.get(event_key)
        if existing is not None:
            existing.urls = sorted(set(existing.urls) | set(cluster.urls))
            # A backfill of an older day must not move last_shipped backwards.
            existing.last_shipped = max(existing.last_shipped, today)
            existing.last_summary = cluster.summary or existing.last_summary
            existing.was_must_know = existing.was_must_know or (
                cluster.cluster_id in must_know_ids
            )
        else:
            entry = MemoryEntry(
                event_key=event_key,
                urls=cluster.urls,
                title=cluster.title,
                first_seen=today,
                last_shipped=today,
                last_summary=cluster.summary,
                was_must_know=cluster.cluster_id in must_know_ids,
            )
            memory.entries.append(entry)
            by_event[event_key] = entry

    return memory


def rebuild_ledger(editions_dir: Path) -> dict[str, str]:
    """Shipped-URL ledger reconstructed from every published edition (oldest date wins)."""
    ledger: dict[str, str] = {}
    for path in sorted(editions_dir.glob("*.json")):
        payload = json.loads(path.read_text())
        date = payload.get("date", path.stem)
        items = [*payload.get("must_know", []), *payload.get("continuing", [])]
        for section in payload.get("sections", {}).values():
            items.extend(section)
        for item in items:
            for source in item.get("sources", []):
                url = source.get("url")
                if url:
                    ledger.setdefault(url, date)
    return ledger


def load_ledger(path: Path, editions_dir: Path | None = None) -> dict[str, str]:
    """Canonical URL -> first date shipped.

    Every edition in `editions_dir` is folded in (oldest date wins), so editions the saved
    ledger never saw, e.g. ones published by another branch, still count as shipped.
    """
    ledger: dict[str, str] = dict(json.loads(path.read_text())["urls"]) if path.exists() else {}
    if editions_dir is not None and editions_dir.exists():
        for url, date in rebuild_ledger(editions_dir).items():
            if url not in ledger or date < ledger[url]:
                ledger[url] = date
    return ledger


def save_ledger(ledger: dict[str, str], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"urls": dict(sorted(ledger.items()))}
    path.write_text(json.dumps(payload, indent=1) + "\n")


def record_ledger(ledger: dict[str, str], clusters: list[Cluster], today: str) -> dict[str, str]:
    for cluster in clusters:
        for url in cluster.urls:
            ledger.setdefault(url, today)
    return ledger


def memory_urls(memory: StoryMemory) -> set[str]:
    urls: set[str] = set()
    for entry in memory.entries:
        urls.update(entry.urls)
    return urls
