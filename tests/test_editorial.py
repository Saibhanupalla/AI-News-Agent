"""V2 editorial quality (ED-1..8): no repeats, balanced sources, real publishers."""

import base64
import json
from datetime import timedelta
from pathlib import Path

import pytest

from pipeline.config import FEEDS_PATH, load_feeds
from pipeline.edition import (
    MUST_KNOW_MIN_VALUE,
    build_and_write_edition,
    build_edition,
    headline_problem,
    slugify,
)
from pipeline.freshness import apply_freshness
from pipeline.ingest import clean_text, ingest_feed
from pipeline.llm import ClusterAnnotation, EditorialDecision
from pipeline.memory import load_ledger, rebuild_ledger, save_ledger
from pipeline.models import Article, Cluster, DropReason, Feed, StoryMemory, StoryType
from pipeline.publishers import publisher_for_url, unwrap_google_news
from pipeline.quality import apply_quality
from tests.conftest import FROZEN_NOW, FROZEN_TODAY, FakeLLM, StubFetcher
from tests.test_freshness import make_cluster


def rss(*items: str) -> bytes:
    return f"""<?xml version="1.0"?><rss version="2.0"
        xmlns:arxiv="http://arxiv.org/schemas/atom"><channel><title>F</title>
        {"".join(items)}</channel></rss>""".encode()


def item(title: str, link: str, hours_old: float = 2, extra: str = "", desc: str = "") -> str:
    published = (FROZEN_NOW - timedelta(hours=hours_old)).strftime("%a, %d %b %Y %H:%M:%S GMT")
    return (
        f"<item><title>{title}</title><link>{link}</link><pubDate>{published}</pubDate>"
        f"<description>{desc}</description>{extra}</item>"
    )


def ingest_one(feed: Feed, body: bytes) -> list[Article]:
    return ingest_feed(feed, StubFetcher({feed.url: body}), now=FROZEN_NOW)


# ED-1: permanent shipped ledger


def test_url_shipped_30_days_ago_is_not_reshipped() -> None:
    cluster = make_cluster("OpenAI publishes a safety post", "https://openai.com/index/safety")
    ledger = {"https://openai.com/index/safety": "2026-07-25"}
    kept, dropped = apply_freshness([cluster], StoryMemory(), FROZEN_NOW, ledger=ledger)
    assert kept == []
    assert dropped == [(cluster, DropReason.ALREADY_SHIPPED)]


def test_cluster_with_a_new_url_alongside_an_old_one_survives_the_ledger() -> None:
    cluster = make_cluster("Lab ships model", "https://lab.example.com/old")
    fresh = cluster.articles[0].model_copy(
        update={
            "url": "https://press.example.com/new",
            "canonical_url": "https://press.example.com/new",
        }
    )
    cluster.articles.append(fresh)
    kept, _ = apply_freshness(
        [cluster], StoryMemory(), FROZEN_NOW, ledger={"https://lab.example.com/old": "2026-07-01"}
    )
    assert kept == [cluster]


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload))


def edition_payload(date: str, urls: list[str]) -> dict:
    items = [
        {
            "cluster_id": f"c{i}",
            "title": "t",
            "summary": "s",
            "topic_ids": ["tools"],
            "story_type": "news",
            "sources": [{"name": "X", "url": url}],
        }
        for i, url in enumerate(urls)
    ]
    return {
        "date": date,
        "intro": "i",
        "must_know": items[:1],
        "sections": {"tools": items[1:]},
        "continuing": [],
    }


def test_ledger_is_seeded_from_past_editions_with_first_date(tmp_path: Path) -> None:
    write_json(tmp_path / "2026-09-01.json", edition_payload("2026-09-01", ["https://a/1"]))
    write_json(
        tmp_path / "2026-09-05.json", edition_payload("2026-09-05", ["https://a/1", "https://a/2"])
    )
    assert rebuild_ledger(tmp_path) == {"https://a/1": "2026-09-01", "https://a/2": "2026-09-05"}
    assert load_ledger(tmp_path / "missing.json", tmp_path)["https://a/2"] == "2026-09-05"


def test_ledger_folds_in_editions_it_never_saw(tmp_path: Path) -> None:
    # E.g. editions another branch's bot published before a merge.
    editions = tmp_path / "editions"
    editions.mkdir()
    path = tmp_path / "ledger.json"
    save_ledger({"https://a/1": "2026-09-05", "https://kept/0": "2026-08-01"}, path)
    write_json(editions / "2026-09-01.json", edition_payload("2026-09-01", ["https://a/1"]))
    write_json(editions / "2026-09-09.json", edition_payload("2026-09-09", ["https://new/2"]))

    ledger = load_ledger(path, editions)

    assert ledger == {
        "https://a/1": "2026-09-01",
        "https://kept/0": "2026-08-01",
        "https://new/2": "2026-09-09",
    }
    save_ledger(ledger, path)
    assert load_ledger(path, editions) == ledger


def test_writing_an_edition_records_only_shipped_urls(data_dir: Path) -> None:
    good = make_cluster("OpenAI launches GPT-6", "https://a.example.com/gpt6")
    weak = make_cluster("Minor plugin update", "https://b.example.com/minor")
    fake = FakeLLM(annotations={weak.cluster_id: annotation(weak, reader_value=0.1)})
    ledger_path = data_dir / "memory" / "shipped_urls.json"
    build_and_write_edition(
        [good, weak],
        StoryMemory(),
        FROZEN_TODAY,
        llm=fake,
        editions_dir=data_dir / "editions",
        memory_path=data_dir / "memory" / "m.json",
        ledger_path=ledger_path,
        story_index_path=data_dir / "memory" / "story_index.json",
    )
    ledger = json.loads(ledger_path.read_text())["urls"]
    assert ledger == {"https://a.example.com/gpt6": FROZEN_TODAY}


# ED-2: drop old items at ingest


def test_old_dated_entries_are_dropped_at_ingest() -> None:
    lab = Feed(name="Lab", url="https://lab.example.com/rss", max_age_hours=48)
    body = rss(
        item("New model", "https://lab.example.com/new", hours_old=3),
        item("Post from last spring", "https://lab.example.com/old", hours_old=24 * 200),
        item("Just outside the window", "https://lab.example.com/edge", hours_old=49),
    )
    titles = [a.title for a in ingest_one(lab, body)]
    assert titles == ["New model"]


def test_max_items_caps_a_firehose_feed_and_arxiv_revisions_are_skipped() -> None:
    arxiv = Feed(name="arXiv cs.AI", url="https://arxiv.example/rss", max_items=2)
    replace = "<arxiv:announce_type>replace</arxiv:announce_type>"
    new = "<arxiv:announce_type>new</arxiv:announce_type>"
    body = rss(
        item("Revised old paper", "https://arxiv.org/abs/1", extra=replace),
        item(
            "Paper A",
            "https://arxiv.org/abs/2",
            extra=new,
            desc="arXiv:2612.00002v1 Announce Type: new Abstract: We study things.",
        ),
        item("Paper B", "https://arxiv.org/abs/3", extra=new),
        item("Paper C", "https://arxiv.org/abs/4", extra=new),
    )
    articles = ingest_one(arxiv, body)
    assert [a.title for a in articles] == ["Paper A", "Paper B"]
    assert articles[0].snippet == "We study things."


# ED-3: per-source cap


def annotation(cluster: Cluster, **overrides) -> ClusterAnnotation:
    values = dict(
        cluster_id=cluster.cluster_id,
        topic_ids=["foundation-models"],
        summary="S.",
        why_it_matters="W.",
        story_type=StoryType.NEWS,
        novelty=0.9,
        reader_value=0.8,
        event_key=f"event-{cluster.cluster_id}",
    )
    values.update(overrides)
    return ClusterAnnotation(**values)


def publisher_cluster(title: str, url: str, publisher: str) -> Cluster:
    cluster = make_cluster(title, url)
    cluster.articles[0].publisher = publisher
    return cluster


def all_items(edition):
    return [
        *edition.must_know,
        *edition.continuing,
        *[i for items in edition.sections.values() for i in items],
    ]


def test_six_openai_stories_ship_at_most_three() -> None:
    openai = [
        publisher_cluster(f"OpenAI post number {n} about {w}", f"https://openai.com/{n}", "OpenAI")
        for n, w in enumerate(["agents", "audio", "safety", "pricing", "chips", "health"])
    ]
    other = publisher_cluster("EU approves AI liability rules", "https://reuters.com/eu", "Reuters")
    values = [0.95, 0.9, 0.85, 0.8, 0.7, 0.6]
    fake = FakeLLM(
        annotations={
            c.cluster_id: annotation(c, reader_value=v) for c, v in zip(openai, values, strict=True)
        }
    )
    edition, _ = build_edition([*openai, other], StoryMemory(), FROZEN_TODAY, fake)
    shipped = all_items(edition)
    openai_items = [i for i in shipped if i.sources[0]["name"] == "OpenAI"]
    assert len(openai_items) == 3
    # The three most valuable OpenAI stories win.
    assert {i.cluster_id for i in openai_items} == {c.cluster_id for c in openai[:3]}
    assert any(i.sources[0]["name"] == "Reuters" for i in shipped)


def test_quality_gate_precap_drops_overflow_with_reason() -> None:
    clusters = [
        publisher_cluster(f"OpenAI ships model feature {w}", f"https://openai.com/{w}", "OpenAI")
        for w in ["alpha", "bravo", "charlie", "delta"]
    ]
    for c in clusters:
        c.articles[0].source_weight = 0.95
    kept, dropped = apply_quality(clusters, max_per_source=2)
    assert len(kept) == 2
    assert [reason for _, reason in dropped] == [DropReason.SOURCE_CAP] * 2


# ED-4: sources


def test_feeds_cover_labs_research_and_policy_and_drop_venturebeat() -> None:
    feeds = load_feeds(FEEDS_PATH)
    publishers = {f.publisher or f.name for f in feeds}
    assert {"Anthropic", "Meta", "arXiv", "Tech Policy Press"} <= publishers
    assert not any("venturebeat" in f.url for f in feeds)
    arxiv = [f for f in feeds if "arxiv" in f.url]
    assert arxiv and all(f.max_items for f in arxiv)
    assert all(f.notes for f in feeds), "every feed documents its source/terms"


# ED-5: real publishers


def test_hacker_news_items_are_credited_to_the_linked_publisher() -> None:
    hn = Feed(name="Hacker News Front Page", url="https://hnrss.org/frontpage", aggregator=True)
    body = rss(
        item(
            "NSA weighs AI crypto limits",
            "https://www.reuters.com/world/nsa-ai",
            desc="Article URL: https://www.reuters.com/world/nsa-ai Comments URL: x",
        ),
        item("Show HN: my tool", "https://news.ycombinator.com/item?id=1"),
        item("Some blog", "https://blog.example.dev/post"),
    )
    articles = ingest_one(hn, body)
    assert [a.publisher for a in articles] == ["Reuters", "Hacker News", "blog.example.dev"]
    assert all(a.source == "Hacker News Front Page" for a in articles)
    assert articles[0].snippet == ""


def test_google_news_items_use_the_item_source_and_drop_the_title_suffix() -> None:
    gn = Feed(name="Google News: AI", url="https://news.google.com/rss/x", aggregator=True)
    opaque = "https://news.google.com/rss/articles/CBMilAFBVV95cUxPMEFf?oc=5"
    body = rss(
        item(
            "Chipmaker raises $400M - Financial Times",
            opaque,
            extra='<source url="https://www.ft.com">Financial Times</source>',
        )
    )
    [article] = ingest_one(gn, body)
    assert article.publisher == "Financial Times"
    assert article.title == "Chipmaker raises $400M"


def test_old_style_google_news_ids_are_unwrapped_to_the_article() -> None:
    target = b"https://www.theverge.com/2026/12/8/ai-story"
    token = base64.urlsafe_b64encode(b"\x08\x13\x22" + bytes([len(target)]) + target + b"\xd2\x01")
    url = f"https://news.google.com/rss/articles/{token.decode().rstrip('=')}?oc=5"
    assert unwrap_google_news(url) == target.decode()
    assert unwrap_google_news("https://news.google.com/rss/articles/CBMilAFBVV95cUxPMEFf") is None


def test_publisher_lookup_matches_subdomains_and_falls_back_to_domain() -> None:
    assert publisher_for_url("https://www.reuters.com/x") == "Reuters"
    assert publisher_for_url("https://feeds.arstechnica.com/x") == "Ars Technica"
    assert publisher_for_url("https://engineering.fb.com/2026/x") == "Meta"
    assert publisher_for_url("https://unknown.example.org/x") == "unknown.example.org"


def test_direct_feed_uses_its_publisher_name_and_sources_dedupe_by_publisher() -> None:
    feed = Feed(name="OpenAI Blog", url="https://openai.com/rss", publisher="OpenAI")
    [article] = ingest_one(feed, rss(item("GPT-6", "https://openai.com/gpt6")))
    assert article.publisher == "OpenAI"
    via_hn = article.model_copy(update={"source": "Hacker News Front Page"})
    cluster = Cluster(cluster_id="c", title="GPT-6", articles=[article, via_hn])
    assert cluster.sources == ["OpenAI"]
    assert cluster.feeds == ["OpenAI Blog", "Hacker News Front Page"]


# ED-6: Must know 1-3, never padded


def three_clusters(values: list[float]) -> tuple[list[Cluster], FakeLLM]:
    clusters = [
        make_cluster(t, f"https://{n}.example.com/s")
        for n, t in enumerate(["Lab ships model", "Court rules on AI case", "Startup raises seed"])
    ]
    fake = FakeLLM(
        annotations={
            c.cluster_id: annotation(c, reader_value=v)
            for c, v in zip(clusters, values, strict=True)
        },
        decision=EditorialDecision(
            headline="Lab ships model as a court rules on an AI case.",
            must_know_cluster_ids=[c.cluster_id for c in clusters],
            section_order=["foundation-models"],
        ),
    )
    return clusters, fake


def test_one_strong_story_makes_a_single_must_know() -> None:
    clusters, fake = three_clusters([0.9, 0.6, 0.6])
    edition, _ = build_edition(clusters, StoryMemory(), FROZEN_TODAY, fake)
    assert [i.cluster_id for i in edition.must_know] == [clusters[0].cluster_id]
    assert len(all_items(edition)) == 3  # the weaker stories still run in sections


def test_strong_day_fills_three_must_know() -> None:
    clusters, fake = three_clusters([0.9, MUST_KNOW_MIN_VALUE, 0.8])
    edition, _ = build_edition(clusters, StoryMemory(), FROZEN_TODAY, fake)
    assert len(edition.must_know) == 3


def test_weak_day_still_has_a_lead_story() -> None:
    clusters, fake = three_clusters([0.6, 0.6, 0.6])
    edition, _ = build_edition(clusters, StoryMemory(), FROZEN_TODAY, fake)
    assert len(edition.must_know) == 1


# ED-7: headline of the day


@pytest.mark.parametrize(
    "headline",
    [
        "Today's AI news brings a new model.",
        "Today, OpenAI ships GPT-6.",
        "This week in AI: models and money.",
        "In AI news, OpenAI ships GPT-6.",
        "The AI landscape shifts as OpenAI ships GPT-6.",
        "",
        " ".join(["word"] * 26) + ".",
        "OpenAI ships GPT-6. The EU approves liability rules.",
    ],
)
def test_formulaic_or_long_headlines_are_rejected(headline: str) -> None:
    assert headline_problem(headline) is not None


def test_a_good_headline_passes() -> None:
    assert (
        headline_problem("OpenAI ships GPT-6 as Brussels signs off on AI liability rules.") is None
    )
    assert headline_problem("Nvidia's $5B bet on U.S. fabs lands as chip curbs tighten.") is None


def test_banned_headline_triggers_one_retry_with_feedback() -> None:
    clusters, _ = three_clusters([0.9, 0.9, 0.9])
    bad = EditorialDecision(
        headline="Today's briefing covers a lot.", must_know_cluster_ids=[], section_order=[]
    )
    good = bad.model_copy(update={"headline": "Lab ships model as a court rules on AI."})
    fake = FakeLLM(decision=[bad, good])
    edition, _ = build_edition(clusters, StoryMemory(), FROZEN_TODAY, fake)
    assert edition.headline == good.headline
    assert len(fake.editorial_calls) == 2
    assert "Today's briefing" in fake.editorial_feedback[1]
    assert edition.intro == ""


def test_headline_falls_back_to_lead_title_after_two_bad_tries() -> None:
    clusters, _ = three_clusters([0.9, 0.9, 0.9])
    bad = EditorialDecision(
        headline="Today: lots happened.",
        must_know_cluster_ids=[clusters[1].cluster_id],
        section_order=[],
    )
    fake = FakeLLM(decision=bad)
    edition, _ = build_edition(clusters, StoryMemory(), FROZEN_TODAY, fake)
    assert len(fake.editorial_calls) == 2
    assert edition.headline == clusters[1].title


def test_event_keys_are_slugged_for_permalinks() -> None:
    assert slugify("OpenAI GPT-6 Launch!") == "openai-gpt-6-launch"
    clusters, _ = three_clusters([0.9, 0.9, 0.9])
    fake = FakeLLM(annotations={clusters[0].cluster_id: annotation(clusters[0], event_key="A/B c")})
    edition, _ = build_edition(clusters[:1], StoryMemory(), FROZEN_TODAY, fake)
    assert edition.must_know[0].event_key == "a-b-c"


# ED-8: snippets are plain text


def test_clean_text_strips_tags_scripts_and_entities() -> None:
    raw = (
        '<p><img src="x.png"/>OpenAI&nbsp;today <b>announced</b> GPT-6 &amp; more.</p>'
        "<script>track()</script><p>Second&#8217;s para</p>"
    )
    assert clean_text(raw) == "OpenAI today announced GPT-6 & more. Second’s para"


def test_ingested_snippets_and_titles_contain_no_html() -> None:
    feed = Feed(name="Decoder", url="https://the-decoder.com/feed/")
    body = rss(
        item(
            "Model &amp; chips",
            "https://the-decoder.com/a",
            desc="&lt;p&gt;&lt;img src='a.png'/&gt;Hello "
            "&lt;a href='x'&gt;world&lt;/a&gt;&lt;/p&gt;",
        )
    )
    [article] = ingest_one(feed, body)
    assert article.title == "Model & chips"
    assert article.snippet == "Hello world"
