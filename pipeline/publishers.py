"""Publisher resolution: show "Reuters", not the feed that happened to carry the link."""

import base64
import json
import re
from urllib.parse import urlsplit

from pipeline.config import PUBLISHERS_PATH

# Registrable domain -> display name, shared with the site (which relabels pre-V2
# editions). Unknown domains fall back to the bare domain.
DOMAIN_NAMES: dict[str, str] = json.loads(PUBLISHERS_PATH.read_text())["domains"]

GOOGLE_NEWS_HOST = "news.google.com"
_URL_IN_BYTES = re.compile(rb"https?://[\x21-\x7e]+")


def host_of(url: str) -> str:
    host = urlsplit(url).hostname or ""
    return host.removeprefix("www.").lower()


def publisher_for_url(url: str) -> str | None:
    """Display name for a URL's site, matching the longest known domain suffix."""
    host = host_of(url)
    if not host:
        return None
    labels = host.split(".")
    for start in range(len(labels) - 1):
        candidate = ".".join(labels[start:])
        if candidate in DOMAIN_NAMES:
            return DOMAIN_NAMES[candidate]
    return host


def is_google_news(url: str) -> bool:
    return host_of(url) == GOOGLE_NEWS_HOST


def unwrap_google_news(url: str) -> str | None:
    """Decode the article URL embedded in a Google News redirect id, when it is there.

    Older ids are base64 protobufs that contain the URL verbatim. Newer ("AU_yqL...")
    ids are opaque and need a request to Google to resolve; those return None.
    """
    if not is_google_news(url):
        return None
    path = urlsplit(url).path
    marker = "/articles/"
    if marker not in path:
        return None
    token = path.split(marker, 1)[1].split("/", 1)[0]
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
    except (ValueError, TypeError):
        return None
    match = _URL_IN_BYTES.search(raw)
    if match is None:
        return None
    return match.group(0).decode("ascii")


def strip_publisher_suffix(title: str, publisher: str) -> str:
    """Google News titles end in " - Publisher"; that suffix defeats clustering."""
    suffix = f" - {publisher}"
    if publisher and title.endswith(suffix):
        return title[: -len(suffix)].rstrip()
    return title
