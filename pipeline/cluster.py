"""Same-day dedupe and clustering: one event, one cluster, many source links."""

import hashlib
import re
from functools import lru_cache

from rapidfuzz import fuzz

from pipeline.models import Article, Cluster

# token_set_ratio ignores word order and duplication; 80 merges reworded headlines
# for the same event but keeps "launch" and "pricing rumor" stories apart.
TITLE_SIMILARITY_THRESHOLD = 80.0

# token_set_ratio scores a title whose words are a subset of another's at ~100, so
# "Introducing GPT-5.4" matched "Introducing GPT-5.4 mini and nano". Requiring the
# order-free full-string score too rejects titles that only share a short prefix.
TITLE_SORT_THRESHOLD = 65.0

# Boilerplate that lab blogs put in front of every post ("Introducing X",
# "Announcing Y"). Left in, it alone was enough to chain unrelated launches.
BOILERPLATE_WORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "announcing",
        "for",
        "in",
        "introducing",
        "new",
        "of",
        "on",
        "our",
        "the",
        "to",
        "with",
    }
)

_VERSION = re.compile(r"\d+(?:\.\d+)*")
_YEAR = re.compile(r"(19|20)\d\d")


def normalize_title(title: str) -> str:
    lowered = title.lower()
    lowered = re.sub(r"[^a-z0-9 ]+", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


@lru_cache(maxsize=65536)
def _match_key(title: str) -> tuple[str, frozenset[str]]:
    """Comparison form: boilerplate dropped, plus the numbers/versions it cites."""
    words = [w for w in normalize_title(title).split() if w not in BOILERPLATE_WORDS]
    # Years ("2026") are context, not identity; versions and amounts are.
    numbers = frozenset(n for n in _VERSION.findall(title.lower()) if not _YEAR.fullmatch(n))
    return " ".join(words), numbers


def titles_match(a: str, b: str) -> bool:
    key_a, nums_a = _match_key(a)
    key_b, nums_b = _match_key(b)
    if not key_a or not key_b:
        return normalize_title(a) == normalize_title(b)
    # "GPT-5.2" vs "GPT-5.4", "$4B" vs "$40B": a different number is a different story.
    if nums_a and nums_b and not (nums_a <= nums_b or nums_b <= nums_a):
        return False
    # token_set_ratio scores subset matches at 100, so a 1-2 word title ("Universe",
    # "Healthcare") would merge with any headline containing it. Require a plain
    # ratio for short titles instead.
    if min(len(key_a.split()), len(key_b.split())) < 3:
        return fuzz.ratio(key_a, key_b) >= 95.0
    return (
        fuzz.token_set_ratio(key_a, key_b) >= TITLE_SIMILARITY_THRESHOLD
        and fuzz.token_sort_ratio(key_a, key_b) >= TITLE_SORT_THRESHOLD
    )


def make_cluster_id(articles: list[Article]) -> str:
    joined = "|".join(sorted(a.canonical_url for a in articles))
    return hashlib.sha256(joined.encode()).hexdigest()[:16]


def cluster_articles(articles: list[Article]) -> list[Cluster]:
    """Greedy clustering: exact canonical URL first, then fuzzy title match.

    A title joins a group only if it matches every distinct title already in it
    (complete-link). Matching any one member let groups chain A~B~C~... until one
    "story" cited 81 unrelated posts.
    """
    groups: list[list[Article]] = []
    group_titles: list[list[str]] = []
    by_url: dict[str, int] = {}

    for article in articles:
        if article.canonical_url in by_url:
            groups[by_url[article.canonical_url]].append(article)
            continue

        matched = None
        for index, titles in enumerate(group_titles):
            if all(titles_match(article.title, title) for title in titles):
                matched = index
                break

        if matched is None:
            groups.append([article])
            group_titles.append([article.title])
            matched = len(groups) - 1
        else:
            groups[matched].append(article)
            if article.title not in group_titles[matched]:
                group_titles[matched].append(article.title)
        by_url[article.canonical_url] = matched

    clusters = []
    for group in groups:
        # Represent the cluster with the most authoritative source's headline.
        lead = max(group, key=lambda a: a.source_weight)
        clusters.append(
            Cluster(
                cluster_id=make_cluster_id(group),
                title=lead.title,
                articles=group,
            )
        )
    return clusters
