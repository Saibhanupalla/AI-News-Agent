# Changelog

All notable changes to this project. Format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); newest first. Dates are UTC
commit dates. The daily bot's `Edition: YYYY-MM-DD` commits are summarized per month.

## 2026-12-12 — V2 M4: story pages, sharing, search and feeds

### Added

- **Story permalinks** (FT-1, FT-2). Every story has a page at `/story/<key>/` with its
  summary, why it matters, outlets and a timeline of every edition it ran in, newest
  first, showing each day's update. Titles on edition pages link to it. When a later
  edition gives a story a different key but shares a link, the old key redirects.
- **Story index** (FT-2). `data/memory/story_index.json` remembers every published
  story beyond the 7-day memory, so a story returning after 10 days is treated as an
  update (30-day window) instead of news. Seeded from all past editions; the pipeline
  and the site group stories with the same rule.
- **Link previews** (FT-3). Build-time 1200×630 Open Graph images per edition and per
  story (Satori + resvg, same fonts as the site), Open Graph and Twitter card tags,
  canonical URLs and per-page titles. `SITE_URL` sets the absolute URLs.
- **Archive topic filter** (FT-4, DS-8). The topic chips now filter the archive too,
  using the same saved picks, with an empty state when nothing matches.
- **Search** (FT-5, DS-8). `/search/` searches every story page with Pagefind, built
  after `astro build`. Results show the headline, date and a highlighted excerpt; the
  query is kept in the URL; there is an empty-results state.
- **Feeds** (FT-6). `/rss.xml` (latest 30 editions), `/sitemap.xml` and `/robots.txt`
  are generated as real files.
- **How this works** (FT-7). A page explaining the six stages (Ingest, Cluster,
  Freshness, Quality, Gemini, Publish) with numbers from the latest run, read from
  `data/stats.json` that the pipeline now writes, all-time totals, and links to the code.
- **Share** (FT-8). Every story has a Share button: the Web Share API where available,
  otherwise the link is copied to the clipboard ("Link copied").
- Search and How this works in the top bar and footer, plus an RSS link.

### Fixed

- Legacy Google News redirect links no longer count as an outlet ("Covered by 2 outlets:
  Reuters, Google News" was one Reuters story). From the M3 review.
- Pre-V2 editions, which have an intro instead of a one-line headline, label it "The
  day" rather than "The day in one line". From the M3 review.
- The shipped-URL ledger and the story index now fold in any edition on disk they
  haven't seen (e.g. ones published on another branch before a merge), so those URLs
  are never republished and returning stories still join their timelines. The story
  index records which editions it covers and was regenerated (779 stories through
  2026-12-22). From the M4 review.

## 2026-12-08 — V2 M3: "The Daily Brief" redesign

### Changed

- **New name and identity** (DS-2, DS-12). The site is now "The Daily Brief": newsprint
  paper (#F5F4F0), near-black ink and one cobalt accent (#1F3BFF). Hairline rules on a
  12-column grid; no cards, shadows, gradients or emoji. Wordmark, SVG/ICO favicons,
  touch icons and a web manifest.
- **Type** (DS-1). Anton for the masthead, Newsreader (optical sizes) for headlines and
  the lead, Inter for text and UI. All three are OFL, self-hosted as subset WOFF2
  (latin + latin-ext via `unicode-range`) with `font-display: swap`; licences ship in
  `web/public/fonts`. Tailwind is gone; styles are plain CSS on design tokens.
- **Masthead** (DS-3). The date is the page's `<h1>` ("TUESDAY 08.12"), followed by
  edition number, story count, reading time and "Updated 07:02 IST" (with the day added
  when an edition was backfilled later). The edition's headline sits under it as "The
  day in one line".
- **Front page** (DS-4, DS-5). The lead story gets an outlined "01", "Why it matters",
  publisher chips and "Covered by N outlets". From 1024px the rest of the edition runs
  as a numbered right-hand column. Stories with one source say "Single source" (DS-7).
- **Topics** (DS-6). The onboarding dialog is replaced by topic chips on every edition
  page. Choices persist in `localStorage` (V1 key kept); stories on other topics move to
  a "Rest of today" drawer; Must know and Continuing always show.
- **Light and dark themes** (DS-2) follow `prefers-color-scheme`, with a toggle stored
  in `localStorage` and applied before first paint.
- **Archive** grouped by month, one row per edition with its lead headline.

### Added

- "New" badges on stories published since the reader's last visit, and a catch-up strip
  of up to 7 missed editions (DS-9). A "Previously" block links the prior edition.
- States (DS-8): "No edition yet today" notice when the latest edition is from an
  earlier day (IST), first-run page with no editions, 404 page, and a note when no topic
  section matches the reader's picks. Empty search and empty archive-filter states ship
  with search and the archive filter in M4.
- AI disclosure in the footer of every page (DS-7).
- Motion is limited to 120-200ms colour/underline transitions, disabled under
  `prefers-reduced-motion`; cross-page view transitions where supported (DS-10).

### Fixed

- Older editions stored feed text with HTML entities (`&#8217;`); the site now decodes
  them when loading editions.
- Daily workflow: a run queued behind an earlier slot now fast-forwards to the latest
  commit before checking whether the day's edition exists (review note on M1).

### Verified

- WCAG 2.2 AA (DS-11): text contrast >= 5.6:1 in both themes (muted text 6.2:1 light, 6.9:1
  dark), 44px tap targets for every control and standalone link, visible focus, skip link, one `<h1>` per
  page, labelled landmarks.
- Lighthouse (local headless Chrome, mobile and desktop presets) on home, archive and
  an edition page: 100 performance, accessibility, best practices and SEO.

## 2026-12-08 — V2 M2: editorial quality

### Fixed

- **Repeated stories** (ED-1, ED-2). 222 of 1,198 shipped URLs had appeared in more than
  one edition, one OpenAI post in 10. Two causes, two fixes: lab blogs publish their
  full history, so items older than the feed's `max_age_hours` are now dropped at ingest
  (a live dry run dropped 1,447 old OpenAI posts, 928 Hugging Face, 292 Anthropic);
  and a permanent ledger, `data/memory/shipped_urls.json` (URL -> first date), drops
  any cluster whose URLs have all shipped before, however long ago. The ledger is seeded
  from all 95 editions (1,198 URLs) and rebuilt from editions if missing. The 7-day
  memory stays for update detection.
- **One source dominating** (ED-3). At most 3 stories per lead publisher per edition,
  the highest reader-value ones kept; the quality gate pre-caps at 6 so tokens are not
  spent on stories that cannot run.
- **Feed names shown as sources** (ED-5). Articles now carry a `publisher`. Direct
  feeds use a configured name ("OpenAI", not "OpenAI Blog"). Aggregators (HN, Google
  News) credit the linked site: HN items via `data/publishers.json` (domain -> name,
  unknown domains shown as the bare domain), Google News items via the item's
  `<source>` with the " - Publisher" title suffix stripped (which also helps
  clustering). Old-style Google News ids are decoded to the article URL; current opaque
  ids cannot be resolved offline and keep the Google link with the real publisher name.
  Distinct-source counts (multi-source bonus) now count publishers, not feeds; feed
  health still counts feeds.
- **Padded Must know** (ED-6). The lead story always runs; Must know slots 2 and 3 need
  reader value >= 0.75. The editor is asked for 1-3 picks and the old "fill to 3 from
  anything" fallback is gone.
- **Formulaic intros** (ED-7). 88 of 95 intros began "Today's...". The editorial call
  now returns a `headline`: one sentence, <= 25 words. A headline that opens with
  banned framing ("Today", "This week", "In AI news", "The AI landscape"...), runs long
  or has two sentences is rejected and retried once with the reason; a second failure
  falls back to the lead story's title. Editions keep a legacy `intro` field for
  pre-V2 files; the schema requires one of the two.
- **HTML in LLM input** (ED-8). Titles and snippets are converted to plain text at
  ingest (tags, scripts, entities); arXiv's "Announce Type" prefix and hnrss's
  link/points boilerplate are removed.

### Changed

- Sources (ED-4): added Anthropic (community mirror; Anthropic has no RSS), Meta
  (engineering.fb.com ML feed; ai.meta.com has no working RSS), arXiv cs.AI and cs.CL
  (15 items each, revisions skipped), Tech Policy Press and the EU AI Act Newsletter
  for policy; replaced VentureBeat (429 on every run) with The Decoder. Every feed has
  a `notes` field on its origin and terms.
- Edition items carry a slugged `event_key` (for permalinks in M4). Updates keep the
  key of the event they continue.

### Verified

- `uv run pytest`: 125 passed (31 new in `tests/test_editorial.py`, one per acceptance
  criterion: 30-day-old URL not reshipped, old-dated entry dropped, 6 OpenAI -> 3,
  1 strong story -> 1 Must know, banned openings rejected and retried, HTML stripped,
  HN/Google News publishers).
- `uv run ruff check pipeline tests`: clean. `pipeline validate`: 95 editions valid.
- Live `pipeline run --date today --no-llm` (manual, not in tests): 16 feeds, 197
  articles after the age filter, 15 clusters through the gates; all new feeds appear in
  the ingest/feed-health log (arXiv cs.CL returned an empty feed that day).
- Web: `npm test` 15 passed; `npm run build` clean (the site shows `headline`, falling
  back to `intro`).

## 2026-12-08 — V2 M1: green and reliable

### Fixed

- **CI red since Nov 30** (CI-1, CI-2). Web build tests asserted "golden" content from
  `data/editions/2026-08-24.json`, which the first bot run overwrote with the real
  edition, and the home page renders the latest edition anyway. The golden edition now
  lives in `web/test/fixtures/data/editions/` and `npm test` builds the site into a temp
  dir with `DATA_DIR` pointing at that fixture tree. The real `2026-08-24.json` is the
  bot's edition and stays as is.
- **11 missed days from Gemini 503s** (REL-1). Retries now back off 10 s, 20 s, 40 s ...
  capped at 160 s, for up to ~10 minutes per call, then switch to a fallback model
  (`gemini-flash-latest`) for the rest of the run. A 404 on the primary model (retired
  id) also falls back. 400/401/403 still fail fast.

### Added

- Retry runs (REL-2): cron slots at 01:30 UTC (07:00 IST, the new publish target), 05:30
  and 11:30 UTC. `pipeline run --if-missing` makes later slots a no-op once the day's
  edition exists; the workflow also skips every LLM/commit step in that case.
- Backfill (REL-3): `workflow_dispatch` input `date`. Gates judge freshness against the
  end of that day and ignore articles published after it.
- `generated_at` (UTC ISO) on every new edition (REL-4); the site shows
  "Updated 07:02 IST" on home and edition pages. Pre-V2 editions omit it.
- `pipeline validate [paths]` (REL-5). The daily workflow validates the new edition
  against the Pydantic schema and runs `npm run build` before committing; either failing
  aborts the commit. CI also validates every committed edition.
- `.python-version` = 3.12 (REL-6). Actions moved to Node 24 runtimes:
  `actions/checkout@v7`, `actions/setup-node@v7`, `astral-sh/setup-uv@v10.4.2` (setup-uv
  no longer publishes a moving major tag).
- CI badge in README (CI-3). CI runs ruff, pytest, edition validation, web tests and the
  real site build on every push and PR.

### Verified

- `uv run pytest`: 92 passed (77 before; 2 network/LLM tests deselected).
- `uv run ruff check pipeline tests`: clean. `actionlint` on both workflows: clean.
- `npm test` (web): 15 passed, built from the fixture only. `npm run build`: 97 pages.

## 2026-11-30

### Fixed

- **Clustering merged unrelated stories** (`b55db7a`). A title joined a cluster if it
  matched *any one* member, so clusters chained (A~B, B~C, ...) into one "story". On
  top of that, `token_set_ratio` scores a title whose words are a subset of another's at
  ~100, and lab-blog boilerplate ("Introducing ...") was enough to link unrelated
  launches. Worst case: the 2026-11-20 edition published one story citing 81 sources
  (62 OpenAI Blog posts plus DeepMind, Hugging Face and Hacker News items). A title must
  now match every distinct title already in the cluster, pass `token_sort_ratio >= 65`
  as well as `token_set_ratio >= 80`, boilerplate words are ignored, and titles that
  cite different numbers or versions ("GPT-5.2" vs "GPT-5.4") never match (years are
  ignored for this check).
  - Measured on the one real raw dump available (`data/raw/2026-08-24.json`, 2,276
    articles, local only): before 1,890 clusters, largest 35 articles, 8 clusters with
    10+ articles; after 2,133 clusters, largest 8, none with 10+.
  - Measured on the 88 archived editions by re-clustering each published story's own
    sources: largest story 81 sources before, 4 after; editions with a story citing
    10+ sources 36 before, 0 after (5+ sources: 51 before, 0 after). Editions store no
    member titles, so 1,175 titles came from the raw dump, 719 were rebuilt from URL
    slugs, and 226 opaque Google News links could not be judged and stayed single.
  - Trade-off: of 50 published stories with 2-4 judgeable sources, 45 now split. Most
    were wrong merges (e.g. hubs like "AI and compute" or "Frontier Model Forum"), but
    roughly a third look like genuine same-event coverage (e.g. a full headline vs a
    terse "gemini 3.5 transcribe" slug), so some days may now show a story twice.
    Same-outlet templated headlines ("X on Hugging Face Inference Providers") still
    merge. Freshness is still judged by a cluster's newest member (unchanged).
- **No retry on Gemini 503** (`b55db7a`). 12 of 101 Daily edition runs failed, every
  one on `ServerError: 503 UNAVAILABLE` ("model is currently experiencing high
  demand"): 10 in the annotate call, 2 in the editorial call. Each of the two calls now
  retries 429/500/502/503/504 up to 3 attempts with exponential backoff (5 s, 10 s) plus
  jitter. Other 4xx and non-API errors fail immediately. Retries re-send the same
  request, so a day still makes two logical Gemini calls (at most 6 HTTP attempts).

### Added

- Regression tests for chaining (real titles from the 2026-11-20 mega-story), subset
  swallowing, version numbers, year handling, and complete-link grouping (`b55db7a`).
- Gemini retry tests with a fake client and real `google.genai` error classes; no
  network (`b55db7a`). Suite: 58 tests before, 77 after (2 network/LLM tests deselected
  by default both times).
- README note on Gemini retry behaviour (`b55db7a`).

### Measured today

- 88 editions published Aug 24 - Nov 29 2026, 85 by the scheduled run and 3 by manual
  reruns (Aug 24 first publish, Sep 11 and Sep 18 after 503 failures). 10 days have no
  edition: Sep 15, Sep 21, Oct 1, Oct 14, Oct 18, Nov 1, Nov 10, Nov 11, Nov 26, Nov 27.
- 89 of 101 Daily edition runs succeeded (85 of 97 scheduled, 4 of 4 manual). All 12
  failures were Gemini 503s.
- Cron is `0 0 * * *` (05:30 IST), but scheduled runs actually started between 06:39
  and 15:06 IST; most (60 of 97) started 08:00-09:59 IST.
- Nov 29 run log: 2,627 articles -> 2,140 clusters -> 129 after freshness -> 6 after
  the quality gate. The committed edition contains 1 story.

## 2026-08 - 2026-11 (bot)

- Daily editions published: Nov 2026 (24 commits), Oct 2026 (28 commits), Sep 2026
  (28 commits), Aug 2026 (8 commits, from Aug 24).

## 2026-08-24

### Fixed

- `702e9b1` Daily edition workflow now registers in GitHub Actions (dropped the
  `inputs` context that kept `daily.yml` from parsing on schedule); `GEMINI_API_KEY`
  can be read from `.env` for local runs.

### Changed

- `bec48c6` PHASES.md status: all phases built, remaining go-live steps listed.

### Added

- `7528067` Phase 9: daily cron workflow (00:00 UTC) with dry-run mode, a guard that
  fails the run on zero ingested articles, and deploy docs in the README.
- `766ca6f` Phase 8: onboarding topic picker, `localStorage` topic filtering and a
  "Rest of today" section, with personalization tests.
- `7a5a067` Phase 7: Astro briefing site with Must know / sections / continuing
  views, archive page, per-date edition permalinks, empty-state handling, and
  build-output tests in CI.
- `1fad8b1` Phase 6: Gemini structured-output client (annotate + editorial calls on
  `gemini-3.1-flash-lite`), edition builder, golden 2026-08-24 edition fixture.
- `5d517b6` Phase 5: quality gate (evergreen/listicle patterns, single-source weight
  floor, multi-source bonus, 15-cluster cap), heuristic topic tags over 8 topics, feed
  health logging, and the short-title clustering fix (1-2 word titles need a
  near-exact match).
- `5bc6276` Phase 4: freshness gate (per-feed max age, 7-day shipped-URL check,
  `possible_update` label for similar titles) backed by a rolling 7-day story memory.
- `44b9287` Phase 3: same-day clustering by canonical URL then fuzzy title, with
  stable cluster ids.
- `03cda14` Phase 2: RSS ingest and normalization (canonical URLs, tracking-param
  stripping) that skips failing feeds instead of aborting.
- `8a45541` Phase 1: hermetic test harness with fixture feeds, a stub fetcher and a
  fake LLM; Pydantic models and the LLM client seam.
- `19213ea` Phase 0: uv-managed Python pipeline, Astro + Tailwind site, CI workflow,
  `data/` layout and 10 curated feeds.
