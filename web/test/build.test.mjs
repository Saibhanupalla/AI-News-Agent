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

test("home page renders Must know stories from the golden edition", () => {
  const html = distHtml("index.html");
  assert.match(html, /Must know/);
  assert.match(html, /OpenAI launches GPT-6 with real-time reasoning/);
  assert.match(html, /EU parliament approves final AI liability rules/);
});

test("stories link out to https sources", () => {
  const html = distHtml("index.html");
  const links = [...html.matchAll(/href="(https:\/\/[^"]+)"[^>]*rel="noopener/g)];
  assert.ok(links.length >= 3, `expected source links, found ${links.length}`);
});

test("continuing stories are labeled as updates", () => {
  const html = distHtml("index.html");
  assert.match(html, /Continuing/);
  assert.match(html, /Update/);
});

test("home and edition pages show when the edition was generated, in IST", () => {
  for (const page of [["index.html"], ["edition", GOLDEN_DATE, "index.html"]]) {
    const html = distHtml(...page);
    assert.match(html, /Updated <time datetime="2026-08-24T01:32:00Z">07:02 IST<\/time>/);
  }
});

test("archive lists the golden edition date", () => {
  const html = distHtml("archive", "index.html");
  assert.match(html, /August 24, 2026/);
  assert.match(html, new RegExp(`/edition/${GOLDEN_DATE}/`));
});

test("edition permalink page was built", () => {
  assert.ok(existsSync(path.join(dist, "edition", GOLDEN_DATE, "index.html")));
});

test("onboarding dialog and settings button ship with the home page", () => {
  const html = distHtml("index.html");
  assert.match(html, /onboard-dialog/);
  assert.match(html, /What do you want in your briefing\?/);
  assert.match(html, /topic-settings-button/);
  assert.match(html, /Rest of today/);
});

test("build with zero editions shows empty state instead of crashing", () => {
  const outDir = buildSite(mkdtempSync(path.join(tmpdir(), "no-data-")));
  const html = readFileSync(path.join(outDir, "index.html"), "utf-8");
  assert.match(html, /No edition yet/);
  assert.ok(readdirSync(outDir).length > 0);
});
