// Client behaviour for edition pages: topic filter, "new since last visit", catch-up
// strip and the stale-edition notice. Everything degrades to the full static edition.
import { DISPLAY_TIMEZONE } from "../lib/timezone";
import {
  dateInZone,
  isNewSince,
  loadLastSeen,
  loadPrefs,
  markSeen,
  missedDates,
  partitionSections,
  savePrefs,
  toggleTopic,
} from "../lib/personalize";

interface CatchUpDay {
  date: string;
  label: string;
  href: string;
  items: { title: string; href: string }[];
}

const storage: Storage | null = (() => {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
})();

const root = document.querySelector<HTMLElement>("[data-edition]");
const editionDate = root?.dataset.editionDate ?? "";
const isFrontPage = root?.dataset.frontPage === "true";

function applyTopics(): void {
  const prefs = storage ? loadPrefs(storage) : null;
  const chips = document.querySelectorAll<HTMLButtonElement>("[data-topic-chip]");
  const chosen = new Set(prefs ?? []);
  for (const chip of chips) {
    const id = chip.dataset.topicChip ?? "";
    const pressed = id === "all" ? chosen.size === 0 : chosen.has(id);
    chip.setAttribute("aria-pressed", String(pressed));
  }

  const rest = document.querySelector<HTMLDetailsElement>("[data-rest]");
  const container = rest?.querySelector("[data-rest-container]");
  if (!rest || !container) return;

  // Put every section back in its original slot before re-partitioning.
  for (const section of [...container.children]) rest.before(section);

  const sections = [...document.querySelectorAll<HTMLElement>("[data-topic-section]")];
  const { visible, collapsed } = partitionSections(
    sections.map((s) => s.dataset.topicSection ?? ""),
    prefs
  );
  const collapsedSet = new Set(collapsed);
  let collapsedStories = 0;
  for (const section of sections) {
    if (collapsedSet.has(section.dataset.topicSection ?? "")) {
      container.appendChild(section);
      collapsedStories += section.querySelectorAll("[data-story]").length;
    }
  }
  rest.hidden = collapsed.length === 0;
  const count = rest.querySelector("[data-rest-count]");
  if (count) count.textContent = `${collapsedStories} ${collapsedStories === 1 ? "story" : "stories"}`;

  const empty = document.querySelector<HTMLElement>("[data-filter-empty]");
  if (empty) empty.hidden = !(sections.length > 0 && visible.length === 0);

  const status = document.querySelector("[data-topic-status]");
  if (status) {
    const labels = [...chips]
      .filter((chip) => chosen.has(chip.dataset.topicChip ?? ""))
      .map((chip) => chip.textContent?.trim() ?? "");
    const moved =
      collapsedStories > 0
        ? ` ${collapsedStories} ${collapsedStories === 1 ? "story" : "stories"} on other topics moved to Rest of today.`
        : "";
    status.textContent =
      chosen.size === 0 ? "Showing all topics." : `Showing ${labels.join(", ")} first.${moved}`;
  }
}

function wireChips(): void {
  for (const chip of document.querySelectorAll<HTMLButtonElement>("[data-topic-chip]")) {
    chip.addEventListener("click", () => {
      if (!storage) return;
      const id = chip.dataset.topicChip ?? "";
      const next = id === "all" ? [] : toggleTopic(loadPrefs(storage), id);
      savePrefs(storage, next);
      applyTopics();
    });
  }
}

function showNewBadges(lastSeen: string | null): void {
  if (!isNewSince(editionDate, lastSeen)) return;
  for (const badge of document.querySelectorAll<HTMLElement>("[data-new-badge]")) {
    badge.hidden = false;
  }
}

function showCatchUp(lastSeen: string | null): void {
  const data = document.getElementById("catch-up-data");
  const section = document.querySelector<HTMLElement>("[data-catch-up]");
  const list = document.querySelector("[data-catch-up-list]");
  if (!data || !section || !list) return;
  const days = JSON.parse(data.textContent ?? "[]") as CatchUpDay[];
  const missed = new Set(missedDates(days.map((d) => d.date), lastSeen, editionDate));
  const toShow = days.filter((d) => missed.has(d.date));
  if (toShow.length === 0) return;

  for (const day of toShow) {
    const li = document.createElement("li");
    li.className = "catchup-day";
    const heading = document.createElement("a");
    heading.className = "catchup-day__date";
    heading.href = day.href;
    heading.textContent = day.label;
    li.append(heading);
    const items = document.createElement("ul");
    for (const story of day.items) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.href = story.href;
      link.textContent = story.title;
      item.append(link);
      items.append(item);
    }
    li.append(items);
    list.append(li);
  }
  const count = section.querySelector("[data-catch-up-count]");
  if (count) {
    count.textContent = `${toShow.length} ${toShow.length === 1 ? "day" : "days"} since your last visit`;
  }
  section.hidden = false;
}

function showStaleNotice(): void {
  const banner = document.querySelector<HTMLElement>("[data-stale-banner]");
  if (!banner) return;
  const today = dateInZone(new Date(), DISPLAY_TIMEZONE);
  if (editionDate < today) banner.hidden = false;
}

wireChips();
applyTopics();
if (isFrontPage && storage) {
  const lastSeen = loadLastSeen(storage);
  showNewBadges(lastSeen);
  showCatchUp(lastSeen);
  markSeen(storage, editionDate);
}
if (isFrontPage) showStaleNotice();
