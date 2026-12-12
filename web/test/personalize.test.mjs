// Unit tests for the pure client-side logic: topic prefs, "new since last visit",
// catch-up and text clean-up. Node strips the TypeScript types on import.
import { test } from "node:test";
import assert from "node:assert/strict";

import {
  CATCH_UP_MAX_DAYS,
  LAST_SEEN_KEY,
  STORAGE_KEY,
  dateInZone,
  daysBetween,
  isNewSince,
  loadLastSeen,
  loadPrefs,
  markSeen,
  matchesTopics,
  missedDates,
  partitionSections,
  savePrefs,
  toggleTopic,
} from "../src/lib/personalize.ts";
import { decodeEntities } from "../src/lib/text.ts";
import { formatUpdated } from "../src/lib/timezone.ts";

function fakeStorage(initial = {}) {
  const store = new Map(Object.entries(initial));
  return {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => store.set(key, String(value)),
  };
}

test("a reader with no stored choice sees everything", () => {
  assert.equal(loadPrefs(fakeStorage()), null);
});

test("prefs filter sections; unchosen topics collapse", () => {
  const sections = ["foundation-models", "research", "policy", "tools"];
  const { visible, collapsed } = partitionSections(sections, ["research"]);
  assert.deepEqual(visible, ["research"]);
  assert.deepEqual(collapsed, ["foundation-models", "policy", "tools"]);
});

test("empty prefs show the full edition", () => {
  const sections = ["foundation-models", "research"];
  assert.deepEqual(partitionSections(sections, []), {
    visible: ["foundation-models", "research"],
    collapsed: [],
  });
  assert.deepEqual(partitionSections(sections, null), {
    visible: ["foundation-models", "research"],
    collapsed: [],
  });
});

test("unknown pref ids are ignored, not crashing", () => {
  const storage = fakeStorage({
    [STORAGE_KEY]: JSON.stringify(["research", "not-a-topic", 42]),
  });
  assert.deepEqual(loadPrefs(storage), ["research"]);
});

test("corrupt storage value degrades to empty prefs", () => {
  const storage = fakeStorage({ [STORAGE_KEY]: "{not json" });
  assert.deepEqual(loadPrefs(storage), []);
});

test("save/load round trip persists across 'reloads'", () => {
  const storage = fakeStorage();
  savePrefs(storage, ["policy", "hardware", "bogus-id"]);
  assert.deepEqual(loadPrefs(storage), ["policy", "hardware"]);
});

test("chips toggle topics on and off, in a stable order", () => {
  let prefs = toggleTopic(null, "policy");
  assert.deepEqual(prefs, ["policy"]);
  prefs = toggleTopic(prefs, "research");
  assert.deepEqual(prefs, ["research", "policy"]);
  prefs = toggleTopic(prefs, "policy");
  assert.deepEqual(prefs, ["research"]);
  assert.deepEqual(toggleTopic(prefs, "research"), []);
});

test("choosing every topic is the same as All", () => {
  const all = ["foundation-models", "research", "startups-funding", "policy", "open-source"];
  const prefs = all.reduce((acc, id) => toggleTopic(acc, id), null);
  const withHardware = toggleTopic(toggleTopic(prefs, "hardware"), "tools");
  assert.deepEqual(toggleTopic(withHardware, "big-tech"), []);
});

test("last-seen only moves forward, so opening old editions doesn't reset it", () => {
  const storage = fakeStorage();
  assert.equal(loadLastSeen(storage), null);
  markSeen(storage, "2026-08-25");
  markSeen(storage, "2026-08-20");
  assert.equal(loadLastSeen(storage), "2026-08-25");
  markSeen(storage, "2026-08-26");
  assert.equal(loadLastSeen(storage), "2026-08-26");
});

test("a malformed last-seen value is treated as a first visit", () => {
  assert.equal(loadLastSeen(fakeStorage({ [LAST_SEEN_KEY]: "yesterday" })), null);
});

test("stories are new only when the edition is newer than the last visit", () => {
  assert.equal(isNewSince("2026-08-25", null), false);
  assert.equal(isNewSince("2026-08-25", "2026-08-25"), false);
  assert.equal(isNewSince("2026-08-25", "2026-08-24"), true);
});

test("catch-up lists missed editions newest first, capped at seven days", () => {
  const dates = Array.from({ length: 12 }, (_, i) => `2026-08-${String(10 + i).padStart(2, "0")}`);
  const missed = missedDates(dates, "2026-08-11", "2026-08-21");
  assert.equal(missed.length, CATCH_UP_MAX_DAYS);
  assert.equal(missed[0], "2026-08-20");
  assert.ok(!missed.includes("2026-08-21"), "the edition on screen is not a missed one");
  assert.ok(!missed.includes("2026-08-11"), "the last-seen edition was already read");
});

test("first-time readers and up-to-date readers have nothing to catch up on", () => {
  const dates = ["2026-08-24", "2026-08-25"];
  assert.deepEqual(missedDates(dates, null, "2026-08-25"), []);
  assert.deepEqual(missedDates(dates, "2026-08-24", "2026-08-25"), []);
});

test("today's date is computed in the display time zone", () => {
  // 20:00 UTC on the 24th is already the 25th in IST.
  const now = new Date("2026-08-24T20:00:00Z");
  assert.equal(dateInZone(now, "Asia/Kolkata"), "2026-08-25");
  assert.equal(dateInZone(now, "UTC"), "2026-08-24");
  assert.equal(daysBetween("2026-08-24", "2026-08-31"), 7);
});

test("'Updated' shows a time, plus the day when the edition was backfilled later", () => {
  assert.equal(formatUpdated("2026-08-24T01:32:00Z", "2026-08-24"), "07:02 IST");
  assert.equal(formatUpdated("2026-12-08T08:40:00Z", "2026-12-01"), "8 Dec, 14:10 IST");
  assert.equal(formatUpdated(null, "2026-08-24"), null);
  assert.equal(formatUpdated("not a date"), null);
});

test("HTML entities left in old editions are decoded", () => {
  assert.equal(decodeEntities("it&#8217;s &#x2018;fine&#x2019;"), "it\u2019s \u2018fine\u2019");
  assert.equal(decodeEntities("R&amp;D &mdash; &unknown;"), "R&D \u2014 &unknown;");
  assert.equal(decodeEntities("plain text"), "plain text");
});

test("archive filter keeps editions covering any chosen topic", () => {
  assert.equal(matchesTopics(["policy", "chips"], null), true);
  assert.equal(matchesTopics(["policy"], []), true);
  assert.equal(matchesTopics(["policy", "chips"], ["chips"]), true);
  assert.equal(matchesTopics(["research"], ["chips", "policy"]), false);
  assert.equal(matchesTopics([], ["policy"]), false);
});
