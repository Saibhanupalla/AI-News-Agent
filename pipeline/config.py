"""Paths and feed configuration."""

import json
from pathlib import Path

from pipeline.models import Feed

REPO_ROOT = Path(__file__).parent.parent
DATA_DIR = REPO_ROOT / "data"
FEEDS_PATH = DATA_DIR / "feeds.json"
PUBLISHERS_PATH = DATA_DIR / "publishers.json"
EDITIONS_DIR = DATA_DIR / "editions"
MEMORY_PATH = DATA_DIR / "memory" / "recent_stories.json"
LEDGER_PATH = DATA_DIR / "memory" / "shipped_urls.json"
STORY_INDEX_PATH = DATA_DIR / "memory" / "story_index.json"
STATS_PATH = DATA_DIR / "stats.json"
RAW_DIR = DATA_DIR / "raw"


def load_feeds(path: Path = FEEDS_PATH) -> list[Feed]:
    payload = json.loads(path.read_text())
    return [Feed.model_validate(entry) for entry in payload["feeds"]]
