"""Long-lived index of events, so a story keeps one permalink and timeline across weeks.

The 7-day memory decides what counts as a repeat; this index outlives it. Each event is
keyed by the event_key of its first appearance (pre-V2 editions: the cluster_id). A later
item joins an event when it carries the same key or shares a source URL. The site groups
editions with the same rule (web/src/lib/stories.ts), so both sides agree on permalinks.
"""

import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from pipeline.cluster import titles_match
from pipeline.models import Cluster

# A story that resurfaces within this window is offered to the LLM as a possible update.
MATCH_WINDOW_DAYS = 30


class IndexedEvent(BaseModel):
    event_key: str
    title: str
    first_seen: str
    last_seen: str
    dates: list[str] = Field(default_factory=list)
    urls: list[str] = Field(default_factory=list)
    last_summary: str = ""
    aliases: list[str] = Field(default_factory=list)


class StoryIndex(BaseModel):
    events: dict[str, IndexedEvent] = Field(default_factory=dict)
    # Edition dates folded in, so editions published elsewhere (e.g. by another branch's
    # bot) are noticed and indexed on the next load.
    editions: list[str] = Field(default_factory=list)

    def seen_dates(self) -> set[str]:
        dates = set(self.editions)
        for event in self.events.values():
            dates.update(event.dates)
        return dates

    def find(self, key: str, urls: list[str]) -> IndexedEvent | None:
        if key in self.events:
            return self.events[key]
        for event in self.events.values():
            if key in event.aliases:
                return event
        url_set = set(urls)
        for event in self.events.values():
            if url_set.intersection(event.urls):
                return event
        return None

    def add(self, key: str, title: str, summary: str, urls: list[str], date: str) -> IndexedEvent:
        event = self.find(key, urls)
        if event is None:
            event = IndexedEvent(event_key=key, title=title, first_seen=date, last_seen=date)
            self.events[key] = event
        elif key != event.event_key and key not in event.aliases:
            event.aliases.append(key)
        if date not in event.dates:
            event.dates = sorted([*event.dates, date])
        event.urls = sorted(set(event.urls) | set(urls))
        event.first_seen = min(event.first_seen, date)
        if date >= event.last_seen:
            event.last_seen = date
            event.title = title
            event.last_summary = summary or event.last_summary
        return event


def _edition_items(payload: dict[str, Any]) -> list[dict[str, Any]]:
    items = [*payload.get("must_know", [])]
    for section in payload.get("sections", {}).values():
        items.extend(section)
    items.extend(payload.get("continuing", []))
    return items


def index_edition(index: StoryIndex, payload: dict[str, Any]) -> StoryIndex:
    date = payload["date"]
    if date not in index.editions:
        index.editions = sorted([*index.editions, date])
    for item in _edition_items(payload):
        urls = [s["url"] for s in item.get("sources", []) if s.get("url")]
        key = item.get("event_key") or item["cluster_id"]
        index.add(key, item["title"], item.get("summary", ""), urls, date)
    return index


def rebuild_story_index(editions_dir: Path) -> StoryIndex:
    index = StoryIndex()
    for path in sorted(editions_dir.glob("*.json")):
        index_edition(index, json.loads(path.read_text()))
    return index


def load_story_index(path: Path, editions_dir: Path | None = None) -> StoryIndex:
    """The saved index, rebuilt from `editions_dir` if it is missing or lacks any edition.

    A full rebuild (rather than appending) keeps event keys identical to the site's
    grouping, which always walks editions oldest first.
    """
    index = StoryIndex.model_validate_json(path.read_text()) if path.exists() else None
    if editions_dir is None or not editions_dir.exists():
        return index or StoryIndex()
    on_disk = {p.stem for p in editions_dir.glob("*.json")}
    if index is None or on_disk - index.seen_dates():
        return rebuild_story_index(editions_dir)
    return index


def save_story_index(index: StoryIndex, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = dict(sorted(index.events.items()))
    saved = StoryIndex(events=ordered, editions=sorted(index.editions))
    path.write_text(saved.model_dump_json(indent=1) + "\n")


def match_event(cluster: Cluster, index: StoryIndex, today: str) -> IndexedEvent | None:
    """A recent indexed event this cluster continues, judged by title similarity."""
    cutoff = (datetime.strptime(today, "%Y-%m-%d") - timedelta(days=MATCH_WINDOW_DAYS)).strftime(
        "%Y-%m-%d"
    )
    for event in index.events.values():
        if event.last_seen >= cutoff and event.last_seen < today and titles_match(
            cluster.title, event.title
        ):
            return event
    return None
