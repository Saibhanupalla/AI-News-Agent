// Build-output tests. Run with: npm test
// Builds the site into a temp dir from web/test/fixtures/data, never from data/editions,
// so real daily editions can't break these assertions.
import { before, test } from "node:test";
import assert from "node:assert/strict";
import { execSync } from "node:child_process";
import { existsSync, readFileSync, mkdtempSync, readdirSync } from "node:fs";
import { tmpdir } from "node:os";
import { gunzipSync } from "node:zlib";
import path from "node:path";
import { fileURLToPath } from "node:url";

const WEB_ROOT = fileURLToPath(new URL("..", import.meta.url));
const FIXTURE_DATA = fileURLToPath(new URL("./fixtures/data", import.meta.url));
const GOLDEN_DATE = "2026-08-24";
const LATEST_DATE = "2026-08-25";

function buildSite(dataDir) {
  const outDir = mkdtempSync(path.join(tmpdir(), "brief-dist-"));
  execSync(`npx astro build --outDir ${JSON.stringify(outDir)}`, {
    cwd: WEB_ROOT,
    env: { ...process.env, DATA_DIR: dataDir, ASTRO_TELEMETRY_DISABLED: "1" },
    stdio: "pipe",
  });
  execSync(`npx pagefind --site ${JSON.stringify(outDir)}`, { cwd: WEB_ROOT, stdio: "pipe" });
  return outDir;
}

let dist;

before(() => {
  dist = buildSite(FIXTURE_DATA);
});

function distHtml(...segments) {
  return readFileSync(path.join(dist, ...segments), "utf-8");
}

test("the masthead is the page's only h1 and carries the edition date", () => {
  const html = distHtml("index.html");
  const h1s = [...html.matchAll(/<h1[\s>]/g)];
  assert.equal(h1s.length, 1);
  assert.match(html, /<h1[^>]*>[\s\S]*TUESDAY|<h1[^>]*>[\s\S]*Tuesday/);
  assert.match(html, /25\.08/);
  assert.match(html, /Edition No\.&nbsp;2|Edition No\.\u00a02/);
  assert.match(html, /5 stories/);
  assert.match(html, /min read/);
});

test("home page shows the latest edition's headline and lead story", () => {
  const html = distHtml("index.html");
  assert.match(html, /The day in one line/);
  assert.match(html, /OpenAI opens GPT-6 to every developer/);
  assert.match(html, /GPT-6 reaches general availability in the OpenAI API/);
  assert.match(html, /Why it matters/);
  assert.match(html, /Covered by 3 outlets/);
});

test("home and edition pages show when the edition was generated, in IST", () => {
  assert.match(
    distHtml("index.html"),
    /Updated <time datetime="2026-08-25T01:31:00Z"[^>]*>07:01 IST<\/time>/
  );
  assert.match(
    distHtml("edition", GOLDEN_DATE, "index.html"),
    /Updated <time datetime="2026-08-24T01:32:00Z"[^>]*>07:02 IST<\/time>/
  );
});

test("stories link out to https sources in a new tab", () => {
  const html = distHtml("index.html");
  const links = [...html.matchAll(/href="(https:\/\/[^"]+)"[^>]*target="_blank"/g)];
  assert.ok(links.length >= 5, `expected source links, found ${links.length}`);
  assert.match(html, /opens in a new tab/);
});

test("single-source stories are labeled and aggregators show the real publisher", () => {
  const html = distHtml("index.html");
  assert.match(html, /Single source/);
  assert.match(html, />\s*Bloomberg\s*</);
  assert.doesNotMatch(html, /Hacker News Front Page/);
});

test("continuing stories are labeled as updates", () => {
  const html = distHtml("index.html");
  assert.match(html, /Continuing/);
  assert.match(html, /Update/);
  assert.match(html, /60-day compliance window/);
});

test("topic chips and the Rest of today drawer ship with every edition page", () => {
  for (const page of [["index.html"], ["edition", GOLDEN_DATE, "index.html"]]) {
    const html = distHtml(...page);
    assert.match(html, /data-topic-chip="all"/);
    assert.match(html, /data-topic-chip="policy"/);
    assert.match(html, /aria-pressed/);
    assert.match(html, /Rest of today/);
  }
});

test("front page links to the previous edition", () => {
  const html = distHtml("index.html");
  assert.match(html, /Previously/);
  assert.match(html, new RegExp(`href="/edition/${GOLDEN_DATE}/"`));
});

test("every page carries the AI disclosure and favicon", () => {
  for (const page of [["index.html"], ["archive", "index.html"], ["404.html"]]) {
    const html = distHtml(...page);
    assert.match(html, /Summaries are AI-generated/);
    assert.match(html, /rel="icon"[^>]*favicon\.svg/);
  }
  assert.ok(existsSync(path.join(dist, "favicon.svg")));
  assert.ok(existsSync(path.join(dist, "favicon.ico")));
});

test("fonts are self-hosted with font-display swap", () => {
  const css = readdirSync(path.join(dist, "_astro"))
    .filter((name) => name.endsWith(".css"))
    .map((name) => readFileSync(path.join(dist, "_astro", name), "utf-8"))
    .join("\n");
  assert.match(css, /font-display:\s*swap/);
  assert.match(css, /\/fonts\/anton-latin-400-normal\.woff2/);
  assert.doesNotMatch(css, /fonts\.googleapis/);
  assert.ok(existsSync(path.join(dist, "fonts", "anton-latin-400-normal.woff2")));
});

test("archive groups editions by month", () => {
  const html = distHtml("archive", "index.html");
  assert.match(html, /August 2026/);
  assert.match(html, new RegExp(`/edition/${GOLDEN_DATE}/`));
  assert.match(html, new RegExp(`/edition/${LATEST_DATE}/`));
});

test("edition permalink pages were built", () => {
  for (const date of [GOLDEN_DATE, LATEST_DATE]) {
    assert.ok(existsSync(path.join(dist, "edition", date, "index.html")));
  }
});

test("a 404 page is built", () => {
  const html = distHtml("404.html");
  assert.match(html, /Not in any edition/);
});

test("build with zero editions shows empty state instead of crashing", () => {
  const outDir = buildSite(mkdtempSync(path.join(tmpdir(), "no-data-")));
  const html = readFileSync(path.join(outDir, "index.html"), "utf-8");
  assert.match(html, /No edition yet/);
  assert.ok(readdirSync(outDir).length > 0);
});

const GPT6_KEY = "77828c37a2298248";

test("legacy Google News redirects don't count as an outlet", () => {
  const html = distHtml("index.html");
  assert.match(html, /Covered by 3 outlets/);
  assert.doesNotMatch(html, /news\.google\.com/);
});

test("every story title links to its permalink page", () => {
  const html = distHtml("edition", LATEST_DATE, "index.html");
  const titleLinks = [...html.matchAll(/class="(?:story|lead)__link"[^>]*href="([^"]+)"|href="([^"]+)"[^>]*class="(?:story|lead)__link"/g)];
  assert.equal(titleLinks.length, 5);
  for (const match of titleLinks) {
    const href = match[1] ?? match[2];
    assert.match(href, /^\/story\/[^/]+\/$/);
    assert.ok(existsSync(path.join(dist, href, "index.html")), `${href} was built`);
  }
});

test("a running story's page shows a dated timeline, newest first", () => {
  const html = distHtml("story", GPT6_KEY, "index.html");
  assert.match(html, /<h1[^>]*>\s*GPT-6 reaches general availability in the OpenAI API/);
  const latest = html.indexOf(`/edition/${LATEST_DATE}/`);
  const first = html.indexOf(`/edition/${GOLDEN_DATE}/`);
  assert.ok(latest > 0 && first > latest, "newest appearance listed first");
  assert.match(html, /General availability arrived a day after launch/);
  assert.match(html, /data-pagefind-body/);
});

test("an event_key that joined an earlier story redirects to it", () => {
  const html = distHtml("story", "openai-gpt6-launch", "index.html");
  assert.match(html, /<meta name="robots" content="noindex"/);
  assert.match(html, new RegExp(`http-equiv="refresh" content="0; url=/story/${GPT6_KEY}/"`));
});

test("pages carry canonical, Open Graph and Twitter card meta", () => {
  const html = distHtml("edition", LATEST_DATE, "index.html");
  assert.match(html, new RegExp(`<link rel="canonical" href="https://[^"]+/edition/${LATEST_DATE}/"`));
  assert.match(html, new RegExp(`<meta property="og:image" content="https://[^"]+/og/edition/${LATEST_DATE}\\.png"`));
  assert.match(html, /<meta name="twitter:card" content="summary_large_image"/);
  assert.match(html, /<meta property="og:description" content="OpenAI opens GPT-6/);
  const story = distHtml("story", GPT6_KEY, "index.html");
  assert.match(story, /<title>GPT-6 reaches general availability/);
  assert.match(story, new RegExp(`og/story/${GPT6_KEY}\\.png`));
});

test("Open Graph images are 1200x630 PNGs", () => {
  for (const file of ["default.png", `edition/${LATEST_DATE}.png`, `story/${GPT6_KEY}.png`]) {
    const png = readFileSync(path.join(dist, "og", file));
    assert.equal(png.subarray(1, 4).toString(), "PNG", file);
    assert.equal(png.readUInt32BE(16), 1200, file);
    assert.equal(png.readUInt32BE(20), 630, file);
  }
});

test("rss.xml, sitemap.xml and robots.txt are real files", () => {
  const rss = distHtml("rss.xml");
  assert.match(rss, /<rss version="2.0"/);
  assert.equal([...rss.matchAll(/<item>/g)].length, 2);
  assert.match(rss, new RegExp(`<link>https://[^<]+/edition/${LATEST_DATE}/</link>`));
  const sitemap = distHtml("sitemap.xml");
  assert.match(sitemap, new RegExp(`/story/${GPT6_KEY}/</loc>`));
  assert.match(sitemap, /\/how-it-works\/<\/loc>/);
  assert.doesNotMatch(sitemap, /openai-gpt6-launch|404/);
  assert.match(distHtml("robots.txt"), /^Sitemap: https:\/\/\S+\/sitemap\.xml$/m);
});

test("the archive has a topic filter with an empty state", () => {
  const html = distHtml("archive", "index.html");
  assert.match(html, /data-topic-chip="policy"/);
  assert.match(html, /data-archive-empty hidden/);
  assert.match(html, /data-topics="[^"]*\w/);
});

test("the search index contains a known headline", () => {
  const html = distHtml("search", "index.html");
  assert.match(html, /role="search"/);
  assert.match(html, /data-search-empty hidden/);
  const fragments = readdirSync(path.join(dist, "pagefind", "fragment"));
  const text = fragments
    .map((file) => gunzipSync(readFileSync(path.join(dist, "pagefind", "fragment", file))).toString())
    .join("\n");
  assert.match(text, /GPT-6 reaches general availability in the OpenAI API/);
  assert.doesNotMatch(text, /"url":"\/archive\//);
});

test("How this works shows every pipeline stage with the latest run's numbers", () => {
  const html = distHtml("how-it-works", "index.html");
  for (const stage of ["Ingest", "Cluster", "Freshness", "Quality", "Gemini", "Publish"]) {
    assert.match(html, new RegExp(`class="stage__name"[^>]*>${stage}<`));
  }
  assert.match(html, /212[\s\S]*articles from 14 of 16 feeds/);
  assert.match(html, /gemini-2\.5-flash/);
  assert.match(html, /Older than the freshness window/);
  assert.match(html, /blob\/master\/pipeline\/freshness\.py/);
});

test("stories have a share button that falls back to copying the link", () => {
  const html = distHtml("index.html");
  assert.match(html, new RegExp(`data-share-url="/story/${GPT6_KEY}/"`));
  const scripts = readdirSync(path.join(dist, "_astro"))
    .filter((file) => file.endsWith(".js"))
    .map((file) => readFileSync(path.join(dist, "_astro", file), "utf-8"))
    .join("\n");
  assert.match(scripts + html, /navigator\.share/);
  assert.match(scripts + html, /clipboard\.writeText/);
});

test("primary navigation reaches search and How this works", () => {
  const html = distHtml("index.html");
  assert.match(html, /href="\/search\/"/);
  assert.match(html, /href="\/how-it-works\/"/);
  assert.match(html, /type="application\/rss\+xml"/);
});
