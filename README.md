# AI News Agent

[![CI](https://github.com/Saibhanupalla/AI-News-Agent/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/Saibhanupalla/AI-News-Agent/actions/workflows/ci.yml)

A daily AI/tech news briefing that runs itself for ~$0/month.

Once a day, a pipeline pulls curated RSS feeds, collapses duplicate coverage into single
stories, drops anything stale or junk, has Gemini write one shared newsletter edition as
JSON, and a static Astro site renders it. Readers pick topics on first visit
(`localStorage`, no accounts) and see their slice of the day.

See [PHASES.md](PHASES.md) for the build plan and locked decisions.

## Layout

```
pipeline/        Python ETL (uv-managed)
web/             Astro static site
data/feeds.json  Curated RSS sources and weights
data/editions/   One published edition JSON per day
data/memory/     7-day story memory (updates) + permanent shipped-URL ledger (no repeats)
tests/           Pytest (hermetic: no live network, no live LLM)
```

## Local development

Pipeline (needs [uv](https://docs.astral.sh/uv/)):

```bash
uv sync
uv run pytest
uv run ruff check pipeline tests
uv run python -m pipeline ingest --date 2026-08-24
uv run python -m pipeline run --date today --no-llm
```

Site (needs Node 22+):

```bash
cd web
npm install
npm run dev      # http://localhost:4321
npm run build
```

## Secrets

Copy `.env.example` to `.env` and set `GEMINI_API_KEY` (Google AI Studio). Only the LLM
stage needs it; ingest and tests run without any key. In GitHub Actions the key lives in
repository secrets, never in the repo.

## Going live (one-time setup)

1. **GitHub**: create a repo and push. `.github/workflows/ci.yml` runs lint, pytest, web
   tests and the site build on every push and PR; `.github/workflows/daily.yml` publishes
   an edition at 01:30 UTC (07:00 IST), with retry slots at 05:30 and 11:30 UTC that only
   build the day if its edition is still missing.
2. **Gemini key**: get a free key at [aistudio.google.com](https://aistudio.google.com),
   add it as the `GEMINI_API_KEY` repository secret (Settings > Secrets and variables >
   Actions).
3. **Cloudflare Pages**: connect the repo at [pages.cloudflare.com](https://pages.cloudflare.com).
   Build settings: framework preset "Astro", root directory `web`, build command
   `npm run build` (Astro, then the Pagefind search index), output directory `dist`.
   Set the environment variable `SITE_URL` to the site's public URL (default
   `https://ai-news-agent-5ad.pages.dev`); canonical links, Open Graph images, RSS and the
   sitemap use it. Every push (including the daily bot commit) rebuilds the site.
4. Test it: Actions tab > "Daily edition" > Run workflow (tick "dry run" first if you
   want a no-LLM rehearsal).

## Operations

- **Add or remove a feed**: edit `data/feeds.json` (name, url, `source_weight` 0-1,
  `max_age_hours`). Higher weight = more trusted. Optional: `publisher` (display name,
  e.g. "OpenAI" for "OpenAI Blog"), `aggregator: true` for feeds that carry other
  sites' links (the linked site is credited, via `data/publishers.json`), `max_items`
  for firehose feeds, and `notes` for where the feed comes from and its terms. Items
  older than `max_age_hours` are dropped at ingest. Watch the "feed health" log lines in
  the daily run and demote feeds with many drops.
- **No repeats**: `data/memory/shipped_urls.json` records every URL ever published and
  the date it first ran. A story whose links have all run before is never published
  again. If the file is missing it is rebuilt from `data/editions/`.
- **Story timelines**: `data/memory/story_index.json` keeps every story ever published
  (key, dates, URLs, last summary) so a story that returns after the 7-day memory window
  is still published as an update and joins its `/story/<key>/` timeline. If the file
  is missing it is rebuilt from `data/editions/`.
- **Run stats**: each run writes `data/stats.json` (feeds, counts per stage, drop
  reasons, models). The site's "How this works" page shows them.
- **Source balance**: at most 3 stories per publisher per edition
  (`MAX_STORIES_PER_SOURCE` in `pipeline/edition.py`); the most valuable ones win.
- **Backfill a missed day**: Actions tab > "Daily edition" > Run workflow, and enter the
  day in the `date` field (`YYYY-MM-DD`). The run only uses articles published up to the
  end of that day, so it works for recent gaps (feeds keep roughly a few days of items).
  If that day's edition already exists the run does nothing.
- **Rerun a day**: delete `data/editions/YYYY-MM-DD.json` and commit, then backfill it as
  above, or run `uv run python -m pipeline run --date YYYY-MM-DD` locally.
- **Dry run without a key**: `uv run python -m pipeline run --date today --no-llm`
  prints the clusters that survived the gates.
- **Validate editions**: `uv run python -m pipeline validate` schema-checks every file in
  `data/editions/`. The daily workflow validates the new edition and builds the site
  before committing; either failing aborts the commit.
- **Gemini errors**: the run makes two Gemini calls (annotate, then editorial). Transient
  errors (429, 500, 502, 503, 504) are retried with capped exponential backoff and jitter
  (10 s, 20 s, 40 s ... up to 160 s) for up to ~10 minutes per call. If the primary model
  (`gemini-3.1-flash-lite`) is still down, or has been retired (404), the run switches to
  `gemini-flash-latest` for the rest of the day. Other 4xx errors fail immediately. If
  both models fail, no edition is committed and a later retry slot tries again.
