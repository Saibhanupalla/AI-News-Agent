// Build-output tests. Run with: npm test
// Builds the site into a temp dir from web/test/fixtures/data, never from data/editions,
// so real daily editions can't break these assertions.
import { before, test } from "node:test";
import assert from "node:assert/strict";
import { execSync } from "node:child_process";
import { existsSync, readFileSync, mkdtempSync, readdirSync } from "node:fs";
import { tmpdir } from "node:os";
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
