"""Ingest: fetch curated RSS feeds and normalize entries into Articles.

A dead feed is skipped with a log line; it must never fail the day.
"""

import hashlib
import html
import logging
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser

from pipeline.http import FeedFetchError, Fetcher
from pipeline.models import Article, Feed
from pipeline.publishers import (
    is_google_news,
    publisher_for_url,
    strip_publisher_suffix,
    unwrap_google_news,
)

logger = logging.getLogger(__name__)

# Query params that identify tracking, not content.
TRACKING_PREFIXES = ("utm_",)
TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref", "cmpid"}

_TAG = re.compile(r"<[^>]+>")
_BLOCK_TAG = re.compile(r"<\s*(br|/p|/div|/li|/h\d)\b[^>]*>", re.IGNORECASE)
_SCRIPT_OR_STYLE = re.compile(r"<(script|style)\b.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_WHITESPACE = re.compile(r"\s+")
# arXiv prefixes every abstract with "arXiv:2612.06323v1 Announce Type: new Abstract:".
_ARXIV_PREFIX = re.compile(r"^arXiv:\S+\s+Announce Type:\s*\S+\s+Abstract:\s*", re.IGNORECASE)
# hnrss "descriptions" are only link/points metadata, which reads as noise to the LLM.
_HN_BOILERPLATE = re.compile(r"^Article URL:\s*\S+\s+Comments URL:", re.IGNORECASE)
# "replace" announcements are revisions of papers that may be years old.
ARXIV_FRESH_TYPES = {"new", "cross"}


def clean_text(raw: str) -> str:
    """Plain text from feed HTML: no tags, no entities, single spaces."""
    text = _SCRIPT_OR_STYLE.sub(" ", raw)
    text = _BLOCK_TAG.sub(" ", text)
    text = _TAG.sub("", text)
    text = html.unescape(text).replace("\xa0", " ")
    return _WHITESPACE.sub(" ", text).strip()


def canonicalize_url(url: str) -> str:
    """Strip tracking params and fragments so the same story compares equal."""
    scheme, netloc, path, query, _fragment = urlsplit(url)
    kept = [
        (key, value)
        for key, value in parse_qsl(query, keep_blank_values=True)
        if not key.lower().startswith(TRACKING_PREFIXES) and key.lower() not in TRACKING_PARAMS
    ]
    return urlunsplit((scheme, netloc, path.rstrip("/") or path, urlencode(kept), ""))


def article_id(canonical_url: str) -> str:
    return hashlib.sha256(canonical_url.encode()).hexdigest()[:16]


def _parse_published(entry: feedparser.FeedParserDict) -> datetime | None:
    for attr in ("published_parsed", "updated_parsed"):
        parsed = entry.get(attr)
        if parsed:
            return datetime(*parsed[:6], tzinfo=UTC)
    return None


def resolve_link(url: str, entry: feedparser.FeedParserDict, feed: Feed) -> tuple[str, str]:
    """(article url, publisher display name) for an entry."""
    if not feed.aggregator:
        return url, feed.publisher or feed.name

    item_source = entry.get("source") or {}
    source_title = (item_source.get("title") or "").strip()
    if is_google_news(url):
        unwrapped = unwrap_google_news(url)
        if unwrapped:
            return unwrapped, source_title or publisher_for_url(unwrapped) or feed.name
        source_href = item_source.get("href") or ""
        return url, source_title or publisher_for_url(source_href) or feed.name
    return url, publisher_for_url(url) or feed.name


def normalize_entry(entry: feedparser.FeedParserDict, feed: Feed) -> Article | None:
    title = clean_text(entry.get("title") or "")
    url = (entry.get("link") or "").strip()
    if not title or not url:
        return None

    url, publisher = resolve_link(url, entry, feed)
    title = strip_publisher_suffix(title, publisher)
    canonical = canonicalize_url(url)
    snippet = clean_text(entry.get("summary") or entry.get("description") or "")
    snippet = _ARXIV_PREFIX.sub("", snippet)
    if _HN_BOILERPLATE.match(snippet):
        snippet = ""

    return Article(
        id=article_id(canonical),
        title=title,
        url=url,
        canonical_url=canonical,
        source=feed.name,
        publisher=publisher,
        published_at=_parse_published(entry),
        snippet=snippet,
        source_weight=feed.source_weight,
        max_age_hours=feed.max_age_hours,
    )


def is_too_old(article: Article, now: datetime) -> bool:
    """Lab blogs publish their full history; anything past the feed's window is not news.

    Undated items pass here and are judged by the freshness gate.
    """
    if article.published_at is None:
        return False
    return article.published_at < now - timedelta(hours=article.max_age_hours)


def ingest_feed(feed: Feed, fetcher: Fetcher, now: datetime | None = None) -> list[Article]:
    """Fetch and normalize one feed. Returns [] on any failure."""
    try:
        body = fetcher.fetch(feed.url)
    except FeedFetchError as exc:
        logger.warning("skipping feed %s: %s", feed.name, exc)
        return []

    parsed = feedparser.parse(body)
    if parsed.bozo and not parsed.entries:
        logger.warning("skipping feed %s: malformed (%s)", feed.name, parsed.bozo_exception)
        return []

    articles: list[Article] = []
    too_old = 0
    for entry in parsed.entries:
        if feed.max_items is not None and len(articles) >= feed.max_items:
            break
        announce = entry.get("arxiv_announce_type")
        if announce and announce not in ARXIV_FRESH_TYPES:
            continue
        article = normalize_entry(entry, feed)
        if article is None:
            continue
        if now is not None and is_too_old(article, now):
            too_old += 1
            continue
        articles.append(article)
    if too_old:
        logger.info("feed %s: dropped %d items older than %dh", feed.name, too_old,
                    feed.max_age_hours)
    return articles


def ingest_all(
    feeds: list[Feed], fetcher: Fetcher, now: datetime | None = None
) -> list[Article]:
    """Ingest every feed, skipping failures. Deduplicates exact canonical URLs."""
    seen: set[str] = set()
    articles: list[Article] = []
    for feed in feeds:
        for article in ingest_feed(feed, fetcher, now):
            if article.canonical_url in seen:
                continue
            seen.add(article.canonical_url)
            articles.append(article)
    logger.info("ingested %d unique articles from %d feeds", len(articles), len(feeds))
    return articles
