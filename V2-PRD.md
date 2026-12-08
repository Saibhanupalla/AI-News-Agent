# AI News Agent — V2 PRD

**Status:** Approved for planning, not started · **Owner:** Sai Bhanu Palla · **Written:** 2026-12-08
**Design reference:** [`docs/v2/concept.jpg`](docs/v2/concept.jpg)

---

## 1. Summary

V2 turns the daily AI briefing into a polished, reliable demo that recruiters and friends can open from GitHub
and enjoy in under a minute, and that anyone can fork to run their own briefing with their own Gemini key.

It is **not** a public commercial launch. Running cost must stay at **$0/month**.

Two ways in, both first-class:

| Path | Who | How |
|---|---|---|
| **Try it live** | Recruiters, friends | Open the Cloudflare Pages link. No sign-up. |
| **Run your own** | Developers who find the repo | "Use this template", add `GEMINI_API_KEY`, enable Actions, connect Cloudflare Pages. Or run locally. |

## 2. Goals and non-goals

### Goals
1. An edition appears every day, and the site says when it was last updated.
2. No story is ever published twice, and no single source dominates an edition.
3. The site looks like an award-quality editorial product, not a Tailwind starter.
4. Features that show engineering skill and give readers a reason to explore: story timelines, permalinks,
   archive with search, RSS, and a "How this works" page.
5. A stranger can fork it and get their own working briefing in about 15 minutes by following the README.
6. CI is green and stays green.

### Non-goals (V2)
- Email digests, accounts, push notifications, paid analytics, custom domain, monetisation.
- Legal pages beyond a short About/methodology note and an AI-summary disclosure.
- Personas or multiple briefings in one deployment (a fork can change topics instead).

## 3. Constraints

- **Cost:** $0. Cloudflare Pages free, GitHub Actions free minutes on a public repo, Gemini API free tier.
  Nothing that needs a credit card.
- **Stack stays:** Python 3.12 pipeline (`uv`), Astro static site in `web/`, editions as JSON in `data/editions/`.
- **Default branch is `master`.**
- **Tests never call real feeds or Gemini** (the existing hermetic test style).
- **Secrets:** only `GEMINI_API_KEY` (GitHub Actions secret). Never commit or print it.

## 4. Current state (audited 2026-12-08, `origin/master`)

- 95 editions (Aug 24 – Dec 7). **11 days missing:** Sep 15, Sep 21, Oct 1, Oct 14, Oct 18, Nov 1, Nov 10,
  Nov 11, Nov 26, Nov 27, Dec 1 — mostly Gemini 503s after only 3 retries within ~15 s.
- Cron `0 0 * * *` actually starts anywhere from 05:53 to 23:49 UTC.
- **CI red since Nov 30:** 2 web tests in `web/test/build.test.mjs` expect "golden" content, but the first bot commit
  overwrote the golden fixture `data/editions/2026-08-24.json`, and the home page renders the *latest* edition.
- Bot commits use `GITHUB_TOKEN`, so they never trigger CI; edition JSON deploys unvalidated.
- **Repeats:** 222 of 1,198 shipped URLs appeared in more than one edition (7-day memory window +
  full-history lab feeds). One OpenAI post appeared in 10 editions.
- **Source balance:** OpenAI Blog ≈ 40% of cited links. VentureBeat returns 429 and never ships.
  Anthropic and Meta are not in `data/feeds.json`.
- 73% of stories cite a single source. Sources are labelled with the *feed* name ("Hacker News Front Page"),
  not the publisher. Google News links are opaque redirect URLs.
- 88 of 95 intros start with "Today's…". Must know is always forced to 3 stories, even on weak days.
- **Design:** one 672px column, system font, stone/amber palette, rounded cards. No `<h1>`, no dark mode,
  no favicon, no OG tags, no sitemap/robots, no 404 (Cloudflare serves `index.html` with 200 for every path).
- Topic filter: modal on first visit, `localStorage` key `ai-briefing-topics`, home page only;
  pressing Esc dismisses without saving, so it reappears every visit.
- Archive is a flat list of dates. No search, RSS, permalinks, share, or timelines.
  `event_key` exists in memory but is not exposed.
- Repo has **no LICENSE**, no description, no homepage URL. Python version is not pinned (runner used 3.14).

## 5. Requirements

Priority: **P0** must ship in V2 · **P1** should ship · **P2** nice to have.

### 5.1 Reliability (P0)

| ID | Requirement | Acceptance |
|---|---|---|
| REL-1 | Gemini retries span minutes, not seconds: exponential backoff up to ~10 min total, then fall back to a second free model (e.g. another Gemini Flash variant). | Unit test with a fake client: 503 × N then success; 503 forever → fallback model used. |
| REL-2 | Workflow-level retry: if the run fails, a second scheduled run later the same day (e.g. `0 3 * * *`) builds the edition if today's file is missing; it is a no-op otherwise. | Running twice on the same day never creates a duplicate commit. |
| REL-3 | Backfill: a manual `workflow_dispatch` input `date` builds a specific missing day. | Documented in README. |
| REL-4 | Each edition records `generated_at` (UTC ISO). The site shows "Updated 07:02 IST" in the masthead. | Visible on home and edition pages. |
| REL-5 | Validate edition JSON against the Pydantic `Edition` schema in the daily workflow **before** committing, and run `npm run build` in `web/` before pushing. A failure aborts the commit. | A deliberately broken edition fails the workflow. |
| REL-6 | Pin Python (`.python-version` = 3.12) and update Actions off deprecated Node 20. | Workflow logs show 3.12. |

### 5.2 CI (P0)

| ID | Requirement | Acceptance |
|---|---|---|
| CI-1 | Web tests use their **own fixture** under `web/test/fixtures/`, not files in `data/editions/`. Build the site in tests against a fixture data dir (env var or config). | `npm test` passes regardless of real editions. |
| CI-2 | Restore `data/editions/2026-08-24.json` to the real edition if needed; never rely on it as a fixture again. | — |
| CI-3 | CI runs pipeline tests (`pytest`), `ruff`, web tests, and `astro build` on every push and PR. | Green badge in README. |

### 5.3 Editorial quality (P0)

| ID | Requirement | Acceptance |
|---|---|---|
| ED-1 | **Permanent shipped ledger** `data/memory/shipped_urls.json` (canonical URL → first date). Any cluster whose URLs were all shipped before is dropped, forever. Keep the 7-day memory for update detection. | Test: an item shipped 30 days ago is not re-shipped. |
| ED-2 | Drop items at ingest whose publish date is older than the feed's `max_age_hours` (lab blogs publish full history). | Test with an old-dated entry. |
| ED-3 | Per-source cap: at most 3 stories per source per edition (configurable). | Test with 6 OpenAI clusters → 3 ship. |
| ED-4 | Sources: add Anthropic news, Meta AI, arXiv cs.AI/cs.CL (title + abstract, capped), and a policy source. Replace or remove VentureBeat. Check each feed's terms. | `feeds.json` updated; feed-health log shows them. |
| ED-5 | Resolve the **real publisher**: for HN and Google News items, use the linked article's domain mapped to a display name (`reuters.com` → "Reuters"); unwrap Google News redirect URLs where possible, else show the publisher name from the feed item. | Story sources show publishers, not feed names. |
| ED-6 | Must know can contain **1–3** stories; never pad with weak items (reader_value threshold). | Test with 1 strong story → 1 Must know. |
| ED-7 | Replace the formulaic intro with a single **"Headline of the day"** sentence (≤ 25 words, no "Today's…"). Prompt + schema change. | Prompt test asserts banned openings are rejected/retried. |
| ED-8 | Strip HTML from snippets before sending to the LLM. | Unit test. |

### 5.4 Design and UX (P0) — see `docs/v2/concept.jpg`

**Direction:** an editorial front page. Off-white newsprint (`#F5F4F0`), black ink, **one** accent (cobalt
`#1F3BFF`). Heavy condensed grotesk for the masthead, an elegant serif for headlines, a highly readable text face.
No cards with shadows, no gradients, no emoji, no stock imagery. Hairline rules, strict 12-column grid,
generous margins.

| ID | Requirement |
|---|---|
| DS-1 | Self-hosted fonts (WOFF2, `font-display: swap`, subset). Suggested pairing: a condensed grotesk (e.g. *Anton*/*Bebas Neue*/*Oswald*-class, OFL) + a serif (e.g. *Newsreader*/*Fraunces*, OFL) + text face (e.g. *Inter*/*Source Serif*). Final choice must be OFL-licensed. |
| DS-2 | Design tokens in CSS custom properties (colour, type scale, spacing, rules). Light and **dark** themes via `prefers-color-scheme` plus a toggle remembered in `localStorage`. |
| DS-3 | **Masthead:** full-width date ("TUESDAY 08.12"), edition number, story count, reading time, "Updated HH:MM IST". It is the page's `<h1>`. |
| DS-4 | **Lead story:** large outlined "01", serif headline, 1–2 line summary, italic "Why it matters", publisher chips, "Covered by N outlets". |
| DS-5 | **Story list:** numbered 02…N in a right column on desktop (≥ 1024px); single column on mobile. Sections by topic with hairline rules. |
| DS-6 | **Topic chips** inline under the masthead (All, Models, Research, Policy, Tools, Funding…), replacing the first-visit modal. Selection persists in `localStorage` and applies on **every** page, including edition pages. Unselected topics collapse into "Rest of today". |
| DS-7 | **Trust cues:** single-source stories show a subtle "Single source" label; footer line "Summaries are AI-generated from the linked reporting." |
| DS-8 | **States:** "No edition yet today — here's yesterday's" fallback; real **404 page**; empty search results; archive with zero results for a filter. |
| DS-9 | **"New since your last visit"**: store last-seen date in `localStorage`; badge new stories; a "Catch up" strip listing Must know from days missed (max 7). |
| DS-10 | Motion: subtle, ≤ 200 ms, disabled under `prefers-reduced-motion`. Optional View Transitions between edition pages. |
| DS-11 | **Accessibility (WCAG 2.2 AA):** one `<h1>` per page, skip link, visible `:focus-visible`, 44px tap targets, AA contrast in both themes, links distinguishable without colour. |
| DS-12 | Favicon + app icons, and a simple wordmark. |

### 5.5 Features (P1 unless noted)

| ID | Requirement | Acceptance |
|---|---|---|
| FT-1 (P0) | **Story permalinks** `/story/<event_key>/` with the latest summary and all sources. | Every story links to its page. |
| FT-2 | **Story timelines:** the story page lists every edition the story appeared in, with dated summaries and `update_delta`s, newest first. Extend memory of `event_key`s beyond 7 days (persist an index file). | A multi-day story shows ≥ 2 dated entries. |
| FT-3 (P0) | **OG images:** generated at build time per edition and per story (e.g. `satori`/`@vercel/og`-style or Astro OG integration) in the site's typography. Plus OG/Twitter meta, canonical URLs, per-page titles ("Tue 8 Dec 2026 — AI Brief"). | Link preview renders in Slack/LinkedIn validators. |
| FT-4 | **Archive:** grouped by month; each day shows the lead headline and story count; topic filter. | — |
| FT-5 | **Search** with Pagefind (static, no server). | Searching a known headline finds it. |
| FT-6 (P0) | **RSS** (`/rss.xml`) of editions, plus `sitemap.xml` and `robots.txt` as real files (no soft 404s). | Valid in an RSS validator. |
| FT-7 (P0) | **"How this works"** page: the pipeline (Ingest → Cluster → Freshness → Quality → Gemini → Publish) as a diagram with live stats from the latest run (articles in, clusters, shipped, sources), and links to the code. This is the recruiter-facing page. | Stats come from a JSON written by the pipeline. |
| FT-8 | **Share** button on stories (Web Share API, fallback copy-link). | — |
| FT-9 (P2) | Lightweight feedback: "Not useful" on a story, stored locally only, used to hide it. | — |

### 5.6 Run your own (P0)

| ID | Requirement |
|---|---|
| SH-1 | Mark the repo as a **GitHub template**. |
| SH-2 | One config file `briefing.config.json` (or `.toml`): site name, tagline, timezone, publish hour, topics (id, label, keywords), feeds, per-source cap, accent colour. Pipeline and site both read it. Defaults reproduce the current AI briefing. |
| SH-3 | `uv run python -m pipeline doctor`: checks Python version, config validity, each feed reachable, `GEMINI_API_KEY` present and valid (one tiny call), and prints plain-language fixes. |
| SH-4 | `uv run python -m pipeline run --no-llm` works with **no API key** (heuristic summaries) so anyone can try it locally. |
| SH-5 | README rewrite: "Try it live" link + GIF at top; what it is (2 sentences); "Run your own in 15 minutes" (template → secret → Actions → Cloudflare Pages, with screenshots); local quick start (3 commands); configuration; troubleshooting; how it works. |
| SH-6 | Add **MIT LICENSE**, repo description, topics, homepage URL. |
| SH-7 | A CI job that runs the README quick start from a clean checkout (`--no-llm`) and builds the site. |

## 6. Success metrics

- 30 consecutive days with an edition (REL).
- 0 repeated URLs across editions after V2 ships (ED-1).
- No source > 35% of cited links over a 14-day window (ED-3/4).
- Lighthouse ≥ 95 for Performance, Accessibility, Best Practices, SEO on home, edition, story pages.
- A fresh fork reaches a live site by following only the README.
- CI green on `master`.

## 7. Milestones

| # | Milestone | Contents | Estimate |
|---|---|---|---|
| M1 | Green and reliable | CI-1…3, REL-1…6 | 2–3 days |
| M2 | Editorial quality | ED-1…8 | 2–3 days |
| M3 | Redesign | DS-1…12 | 4–5 days |
| M4 | Features | FT-1…8 | 3–4 days |
| M5 | Run your own + launch polish | SH-1…7, Lighthouse pass, portfolio link | 2 days |

## 8. Risks

| Risk | Mitigation |
|---|---|
| Gemini free-tier limits or outages | REL-1/2 backoff, fallback model, second daily run. |
| Feed terms (Google News RSS is personal/non-commercial) | Fine for a non-commercial demo; document in README; drop if terms change. |
| Splitting real same-event stories (clustering trade-off from Nov 30) | Keep; timelines (FT-2) make duplicates less visible. Revisit with an embedding-based merge only if cheap. |
| Repo growth from daily commits | ~4 MB/year; acceptable. |

## 9. Decisions (2026-12-08)

1. Product name: **The Daily Brief**.
2. Publish time target: **07:00 IST** (01:30 UTC), with the retry run later the same day.

## 10. Rules for whoever implements this

- **Work in a fresh worktree or clone from `origin/master`.** The local clone at `/Users/saibhanu/Projects/AI-News-Agent`
  is ~97 commits behind and has the owner's uncommitted edits (`data/editions/2026-08-24.json`,
  `web/test/build.test.mjs`, untracked `data/memory/recent_stories.json`). Do **not** stage, revert, or commit them.
- Work on a branch `v2`; small commits by milestone; stage files by explicit path.
- Add a dated entry to `CHANGELOG.md` for every milestone (what changed, why, and how it was verified).
- Never print or commit secrets. Tests must not call real feeds or Gemini.
- Do not change the live deployment or merge to `master` without the owner's go-ahead.
