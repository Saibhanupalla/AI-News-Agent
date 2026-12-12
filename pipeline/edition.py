"""Build the daily edition: apply LLM judgments, enforce editorial rules, write JSON."""

import logging
import re
from datetime import UTC, datetime
from pathlib import Path

from pipeline.config import EDITIONS_DIR, LEDGER_PATH, MEMORY_PATH, STORY_INDEX_PATH
from pipeline.llm import EditorialDecision, LLMClient
from pipeline.memory import (
    load_ledger,
    record_ledger,
    record_shipped,
    save_ledger,
    save_memory,
)
from pipeline.models import (
    TOPIC_IDS,
    Cluster,
    DropReason,
    Edition,
    EditionItem,
    FreshnessLabel,
    StoryMemory,
    StoryType,
)
from pipeline.quality import cap_per_source
from pipeline.story_index import index_edition, load_story_index, save_story_index

logger = logging.getLogger(__name__)

READER_VALUE_CUTOFF = 0.55
# A repeat must-know needs at least this novelty to headline again.
MAJOR_UPDATE_NOVELTY = 0.8
MUST_KNOW_MAX = 3
# The lead story always runs; Must know slots 2-3 need this reader value, so a quiet
# day shows one strong story instead of padding with weak ones.
MUST_KNOW_MIN_VALUE = 0.75
MAX_STORIES_PER_SOURCE = 3

HEADLINE_MAX_WORDS = 25
# Formulaic openings: 88 of 95 pre-V2 intros began "Today's...".
BANNED_HEADLINE_OPENINGS = re.compile(
    r"^\W*(today\b|today['’]s|todays\b|this (week|morning|day)\b|in (today|ai|tech)\b"
    r"|the (ai|tech) (world|landscape|industry)\b|welcome\b|here['’]s\b|ai news\b)",
    re.IGNORECASE,
)
_SENTENCE_BREAK = re.compile(r"[.!?]\s+[A-Z\"“]")


def headline_problem(headline: str) -> str | None:
    """Why a headline breaks the house style, or None if it is fine."""
    text = headline.strip()
    if not text:
        return "it is empty."
    if BANNED_HEADLINE_OPENINGS.match(text):
        return "it opens with a banned framing phrase such as 'Today'."
    words = len(text.split())
    if words > HEADLINE_MAX_WORDS:
        return f"it has {words} words; the limit is {HEADLINE_MAX_WORDS}."
    if _SENTENCE_BREAK.search(text):
        return "it is more than one sentence."
    return None


def slugify(text: str, max_length: int = 80) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:max_length].rstrip("-")


def apply_annotations(
    clusters: list[Cluster],
    llm: LLMClient,
) -> tuple[list[Cluster], list[tuple[Cluster, DropReason]]]:
    """Run the batched annotation call and enforce ship/drop rules."""
    annotations = {a.cluster_id: a for a in llm.annotate_clusters(clusters)}
    kept: list[Cluster] = []
    dropped: list[tuple[Cluster, DropReason]] = []

    for cluster in clusters:
        annotation = annotations.get(cluster.cluster_id)
        if annotation is None:
            dropped.append((cluster, DropReason.LOW_QUALITY))
            continue

        cluster.topic_ids = [t for t in annotation.topic_ids if t in TOPIC_IDS] or (
            cluster.topic_ids
        )
        cluster.summary = annotation.summary
        cluster.why_it_matters = annotation.why_it_matters
        cluster.story_type = annotation.story_type
        cluster.novelty = annotation.novelty
        cluster.reader_value = annotation.reader_value
        # Freshness already matched updates to a remembered event; keep that key so a
        # story's timeline stays on one permalink.
        cluster.event_key = (
            cluster.event_key
            or slugify(annotation.event_key)
            or cluster.cluster_id
        )
        cluster.update_delta = annotation.update_delta

        if cluster.freshness == FreshnessLabel.POSSIBLE_UPDATE:
            if not cluster.update_delta.strip():
                dropped.append((cluster, DropReason.NO_NEW_FACT))
                continue
            cluster.story_type = StoryType.UPDATE

        if cluster.story_type not in (StoryType.NEWS, StoryType.UPDATE):
            dropped.append((cluster, DropReason.EVERGREEN))
            continue
        if cluster.reader_value is None or cluster.reader_value < READER_VALUE_CUTOFF:
            dropped.append((cluster, DropReason.LOW_READER_VALUE))
            continue

        kept.append(cluster)

    for cluster, reason in dropped:
        logger.info("llm drop [%s]: %s", reason.value, cluster.title)
    return kept, dropped


def apply_source_cap(
    clusters: list[Cluster], limit: int = MAX_STORIES_PER_SOURCE
) -> tuple[list[Cluster], list[Cluster]]:
    """At most `limit` stories per lead publisher; the most valuable ones win."""
    ranked = sorted(clusters, key=lambda c: c.reader_value or 0.0, reverse=True)
    kept, overflow = cap_per_source(ranked, limit)
    for cluster in overflow:
        logger.info("source cap drop [%s]: %s", cluster.lead_publisher, cluster.title)
    kept_ids = {c.cluster_id for c in kept}
    # Preserve the caller's order for what survives.
    return [c for c in clusters if c.cluster_id in kept_ids], overflow


def to_item(cluster: Cluster) -> EditionItem:
    return EditionItem(
        cluster_id=cluster.cluster_id,
        event_key=cluster.event_key,
        title=cluster.title,
        summary=cluster.summary,
        why_it_matters=cluster.why_it_matters,
        topic_ids=cluster.topic_ids,
        story_type=cluster.story_type or StoryType.NEWS,
        update_delta=cluster.update_delta,
        sources=[
            {"name": article.display_publisher, "url": article.canonical_url}
            for article in cluster.articles
        ],
    )


def pick_must_know(
    ordered_ids: list[str],
    clusters: list[Cluster],
    memory: StoryMemory,
) -> list[Cluster]:
    """1-3 editorial picks, minus repeat headlines (unless a major update).

    The first eligible pick always runs as the lead; the rest must clear
    MUST_KNOW_MIN_VALUE. Falls back to reader value only if the editor picked nothing
    usable.
    """
    was_must_know = {e.event_key for e in memory.entries if e.was_must_know}
    by_id = {c.cluster_id: c for c in clusters}

    def eligible(cluster: Cluster) -> bool:
        if cluster.event_key not in was_must_know:
            return True
        return (
            cluster.story_type == StoryType.UPDATE
            and (cluster.novelty or 0) >= MAJOR_UPDATE_NOVELTY
        )

    candidates = [by_id[i] for i in dict.fromkeys(ordered_ids) if i in by_id]
    candidates = [c for c in candidates if eligible(c)]
    if not candidates:
        ranked = sorted(clusters, key=lambda c: c.reader_value or 0.0, reverse=True)
        candidates = [c for c in ranked if eligible(c)][:1]

    picked: list[Cluster] = []
    for cluster in candidates:
        if len(picked) >= MUST_KNOW_MAX:
            break
        if picked and (cluster.reader_value or 0.0) < MUST_KNOW_MIN_VALUE:
            continue
        picked.append(cluster)
    return picked


def decide_editorial(llm: LLMClient, clusters: list[Cluster]) -> EditorialDecision:
    """Editorial call with one retry if the headline breaks the house style."""
    decision = llm.editorial(clusters)
    problem = headline_problem(decision.headline)
    if problem is None:
        return decision
    logger.warning("headline rejected (%s): %r; retrying once", problem, decision.headline)
    retry = llm.editorial(clusters, feedback=f'"{decision.headline}" - {problem}')
    if headline_problem(retry.headline) is None:
        return retry
    logger.warning("headline rejected again: %r; using the lead story title", retry.headline)
    return retry.model_copy(update={"headline": ""})


def build_edition(
    clusters: list[Cluster],
    memory: StoryMemory,
    date: str,
    llm: LLMClient,
    now: datetime | None = None,
    max_per_source: int = MAX_STORIES_PER_SOURCE,
) -> tuple[Edition, StoryMemory]:
    generated_at = (now or datetime.now(UTC)).replace(microsecond=0)
    kept, _dropped = apply_annotations(clusters, llm)
    kept, _capped = apply_source_cap(kept, max_per_source)

    if not kept:
        edition = Edition(
            date=date, generated_at=generated_at, headline="No qualifying stories today.",
            must_know=[], sections={}, continuing=[],
        )
        return edition, memory

    decision = decide_editorial(llm, kept)
    must_know_clusters = pick_must_know(decision.must_know_cluster_ids, kept, memory)
    must_know_ids = {c.cluster_id for c in must_know_clusters}
    headline = decision.headline.strip() or (
        must_know_clusters[0].title if must_know_clusters else kept[0].title
    )

    continuing = [
        c for c in kept if c.story_type == StoryType.UPDATE and c.cluster_id not in must_know_ids
    ]
    continuing_ids = {c.cluster_id for c in continuing}

    section_order = [t for t in decision.section_order if t in TOPIC_IDS] or TOPIC_IDS
    sections: dict[str, list[EditionItem]] = {}
    for cluster in kept:
        if cluster.cluster_id in must_know_ids or cluster.cluster_id in continuing_ids:
            continue
        primary_topic = next(
            (t for t in section_order if t in cluster.topic_ids),
            cluster.topic_ids[0] if cluster.topic_ids else "tools",
        )
        sections.setdefault(primary_topic, []).append(to_item(cluster))

    ordered_sections = {t: sections[t] for t in section_order if t in sections}
    for topic, items in sections.items():
        ordered_sections.setdefault(topic, items)

    edition = Edition(
        date=date,
        generated_at=generated_at,
        headline=headline,
        must_know=[to_item(c) for c in must_know_clusters],
        sections=ordered_sections,
        continuing=[to_item(c) for c in continuing],
    )
    updated_memory = record_shipped(memory, kept, date, must_know_ids=must_know_ids)
    return edition, updated_memory


def shipped_clusters(edition: Edition, clusters: list[Cluster]) -> list[Cluster]:
    shipped_ids = {i.cluster_id for i in edition.must_know + edition.continuing}
    shipped_ids |= {i.cluster_id for items in edition.sections.values() for i in items}
    return [c for c in clusters if c.cluster_id in shipped_ids]


def build_and_write_edition(
    clusters: list[Cluster],
    memory: StoryMemory,
    date: str,
    llm: LLMClient | None = None,
    editions_dir: Path = EDITIONS_DIR,
    memory_path: Path = MEMORY_PATH,
    ledger_path: Path = LEDGER_PATH,
    now: datetime | None = None,
    story_index_path: Path = STORY_INDEX_PATH,
) -> Path:
    if llm is None:
        from pipeline.gemini import GeminiClient

        llm = GeminiClient()

    edition, updated_memory = build_edition(clusters, memory, date, llm, now=now)

    editions_dir.mkdir(parents=True, exist_ok=True)
    out = editions_dir / f"{date}.json"
    ledger = load_ledger(ledger_path, editions_dir)
    # Load before writing the edition so a missing index is seeded without today's items.
    story_index = load_story_index(story_index_path, editions_dir)
    record_ledger(ledger, shipped_clusters(edition, clusters), date)
    index_edition(story_index, edition.model_dump(mode="json"))
    out.write_text(edition.model_dump_json(indent=2))
    save_memory(updated_memory, memory_path)
    save_ledger(ledger, ledger_path)
    save_story_index(story_index, story_index_path)
    return out
