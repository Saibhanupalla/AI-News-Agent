"""Phase 3: same-day dedupe and clustering."""

from pipeline.cluster import cluster_articles, titles_match
from pipeline.ingest import article_id, canonicalize_url, ingest_all
from pipeline.models import Article, Feed
from tests.conftest import StubFetcher, fixture_feed


def article(title: str, url: str, source: str = "Fixture", weight: float = 0.5) -> Article:
    canonical = canonicalize_url(url)
    return Article(
        id=article_id(canonical),
        title=title,
        url=url,
        canonical_url=canonical,
        source=source,
        source_weight=weight,
    )


def test_same_url_twice_is_one_cluster() -> None:
    a = article("OpenAI launches GPT-6", "https://a.example.com/gpt6", source="Outlet A")
    b = article("OpenAI launches GPT-6", "https://a.example.com/gpt6", source="Outlet B")
    clusters = cluster_articles([a, b])
    assert len(clusters) == 1
    assert sorted(clusters[0].sources) == ["Outlet A", "Outlet B"]


def test_same_story_different_urls_similar_titles_is_one_cluster() -> None:
    a = article(
        "OpenAI launches GPT-6 with real-time reasoning",
        "https://techpress.example.com/gpt6-launch",
        source="Tech Press Daily",
    )
    b = article(
        "OpenAI unveils GPT-6, promises real-time reasoning",
        "https://wire.example.com/openai-gpt6",
        source="Aggregator Wire",
    )
    clusters = cluster_articles([a, b])
    assert len(clusters) == 1
    assert len(clusters[0].urls) == 2


def test_unrelated_titles_stay_separate() -> None:
    a = article("OpenAI launches GPT-6", "https://a.example.com/gpt6")
    b = article("EU approves AI liability rules", "https://b.example.com/eu-rules")
    assert len(cluster_articles([a, b])) == 2


def test_launch_and_pricing_rumor_do_not_merge() -> None:
    assert not titles_match("Gemini 3 launch", "Gemini 3 pricing rumor")


def test_short_title_does_not_swallow_headlines_containing_it() -> None:
    # Regression from the first live run: OpenAI's feed lists pages titled
    # "Universe" / "Healthcare"; token_set_ratio merged them with any headline
    # containing that word.
    assert not titles_match("Universe", "New simulation maps the observable universe")
    assert not titles_match("Healthcare", "AI healthcare startup raises $50M")
    assert titles_match("Universe", "Universe")


# Real OpenAI Blog titles from the 2026-11-20 edition's single "story" that cited 81
# sources: single-link matching chained them through the shared "Introducing GPT-".
NOV_20_CHAIN = [
    "Introducing GPT-Live",
    "Introducing new capabilities to GPT-Rosalind",
    "Introducing GPT-5.5",
    "Introducing GPT-Rosalind for life sciences research",
    "Introducing GPT-5.4 mini and nano",
    "Introducing GPT-5.4",
    "Introducing GPT-5.3-Codex-Spark",
    "Introducing GPT-5.3-Codex",
    "Introducing the Codex app",
    "Introducing GPT-5.2-Codex",
    "Introducing GPT-5.2",
    "Introducing upgrades to Codex",
    "Introducing GPT-5 for developers",
    "Introducing GPT-5",
    "Introducing OpenAI for Australia",
    "Introducing OpenAI for Countries",
]


def test_distinct_launches_do_not_chain_into_one_story() -> None:
    articles = [
        article(title, f"https://openai.com/index/{i}", source="OpenAI Blog")
        for i, title in enumerate(NOV_20_CHAIN)
    ]
    clusters = cluster_articles(articles)
    assert max(len(c.articles) for c in clusters) <= 2
    assert len(clusters) >= len(NOV_20_CHAIN) - 2


def test_subset_title_does_not_swallow_longer_headline() -> None:
    # token_set_ratio scores these 100 / 86; they are different launches.
    assert not titles_match("Introducing GPT-5.4", "Introducing GPT-5.4 mini and nano")
    assert not titles_match("Introducing GPT-Live", "Introducing new capabilities to GPT-Rosalind")
    assert not titles_match("Introducing the Codex app", "Introducing upgrades to Codex")


def test_different_version_numbers_are_different_stories() -> None:
    assert not titles_match("Introducing GPT-5.2", "Introducing GPT-5.4")
    assert not titles_match("Introducing GPT-5", "Introducing GPT-5.5")
    assert not titles_match(
        "Anthropic raises $4B in new round", "Anthropic raises $40B in new round"
    )


def test_years_do_not_block_a_match() -> None:
    # {18, 2026} vs {18, 9} would fail the number check if years counted.
    assert titles_match(
        "Apple sets iPhone 18 launch event date for 2026",
        "Apple sets iPhone 18 launch event date for September 9",
    )


def test_cluster_requires_match_with_every_member(monkeypatch) -> None:
    # A~B and B~C but not A~C: single-link put all three together.
    linked = {frozenset({"A", "B"}), frozenset({"B", "C"})}
    monkeypatch.setattr(
        "pipeline.cluster.titles_match", lambda x, y: x == y or frozenset({x, y}) in linked
    )
    a = article("A", "https://a.example.com/a")
    b = article("B", "https://b.example.com/b")
    c = article("C", "https://c.example.com/c")
    clusters = cluster_articles([a, b, c])
    assert sorted(len(cl.articles) for cl in clusters) == [1, 2]
    assert [x.title for x in clusters[0].articles] == ["A", "B"]


def test_tracking_param_urls_collapse() -> None:
    a = article("Cerebra raises $400M", "https://wire.example.com/cerebra?utm_source=rss")
    b = article("Cerebra raises $400M", "https://wire.example.com/cerebra?fbclid=zzz")
    clusters = cluster_articles([a, b])
    assert len(clusters) == 1


def test_cluster_ids_are_stable() -> None:
    a = article("Story one", "https://a.example.com/1")
    b = article("Story two about something else", "https://b.example.com/2")
    first = {c.cluster_id for c in cluster_articles([a, b])}
    second = {c.cluster_id for c in cluster_articles([a, b])}
    assert first == second


def test_cluster_title_comes_from_highest_weight_source() -> None:
    a = article("OpenAI unveils GPT-6, promises real-time reasoning", "https://w.example.com/1")
    b = article(
        "OpenAI launches GPT-6 with real-time reasoning",
        "https://lab.example.com/gpt6",
        source="Frontier Lab Blog",
        weight=0.95,
    )
    [cluster] = cluster_articles([a, b])
    assert cluster.title == b.title


def test_terse_lab_title_stays_separate_from_press_coverage() -> None:
    # Known v1 limitation: "Introducing GPT-6" scores ~45 vs press headlines, far below
    # the merge threshold. Lowering the threshold enough to merge it would also merge
    # "launch" with "pricing rumor" (~70). The lab post ships as its own cluster.
    a = article("OpenAI launches GPT-6 with real-time reasoning", "https://p.example.com/gpt6")
    b = article("Introducing GPT-6", "https://lab.example.com/gpt6", source="Frontier Lab Blog")
    assert len(cluster_articles([a, b])) == 2


def test_fixture_pack_collapses_to_known_count() -> None:
    feeds = [
        Feed(name="Tech Press Daily", url="https://techpress.example.com/rss", source_weight=0.8),
        Feed(name="Frontier Lab Blog", url="https://lab.example.com/feed", source_weight=0.95),
        Feed(name="Aggregator Wire", url="https://wire.example.com/rss", source_weight=0.5),
    ]
    fetcher = StubFetcher(
        {
            feeds[0].url: fixture_feed("tech_press.xml"),
            feeds[1].url: fixture_feed("lab_blog.xml"),
            feeds[2].url: fixture_feed("aggregator.xml"),
        }
    )
    articles = ingest_all(feeds, fetcher)
    clusters = cluster_articles(articles)

    # 8 articles in. The two reworded press GPT-6 headlines merge; the terse lab post
    # ("Introducing GPT-6") stays its own cluster (see limitation test above).
    press_gpt6 = [c for c in clusters if "GPT-6" in c.title and len(c.articles) == 2]
    assert len(press_gpt6) == 1
    assert sorted(press_gpt6[0].sources) == ["Aggregator Wire", "Tech Press Daily"]
    assert len(clusters) == 7

    for cluster in clusters:
        assert cluster.sources
        assert cluster.urls
