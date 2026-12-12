// Archive topic filter. Uses the same stored picks as edition pages; without JS (or
// storage) the full archive shows.
import { loadPrefs, matchesTopics, savePrefs, toggleTopic } from "../lib/personalize";

const storage: Storage | null = (() => {
  try {
    return window.localStorage;
  } catch {
    return null;
  }
})();

function apply(): void {
  const prefs = storage ? loadPrefs(storage) : null;
  const chosen = new Set(prefs ?? []);
  const chips = [...document.querySelectorAll<HTMLButtonElement>("[data-topic-chip]")];
  for (const chip of chips) {
    const id = chip.dataset.topicChip ?? "";
    chip.setAttribute("aria-pressed", String(id === "all" ? chosen.size === 0 : chosen.has(id)));
  }

  let shown = 0;
  for (const month of document.querySelectorAll<HTMLElement>("[data-archive-month]")) {
    let monthShown = 0;
    for (const day of month.querySelectorAll<HTMLElement>("[data-topics]")) {
      const match = matchesTopics((day.dataset.topics ?? "").split(" ").filter(Boolean), prefs);
      day.hidden = !match;
      if (match) monthShown++;
    }
    month.hidden = monthShown === 0;
    shown += monthShown;
  }

  const labels = chips
    .filter((chip) => chosen.has(chip.dataset.topicChip ?? ""))
    .map((chip) => chip.textContent?.trim() ?? "");
  const empty = document.querySelector<HTMLElement>("[data-archive-empty]");
  if (empty) {
    empty.hidden = shown > 0;
    const topicText = empty.querySelector("[data-archive-empty-topics]");
    if (topicText) topicText.textContent = labels.join(" or ");
  }
  const count = document.querySelector("[data-archive-count]");
  if (count) count.textContent = `${shown} ${shown === 1 ? "edition" : "editions"}`;
  const status = document.querySelector("[data-topic-status]");
  if (status) {
    status.textContent =
      chosen.size === 0
        ? "Showing every edition."
        : `Showing ${shown} ${shown === 1 ? "edition" : "editions"} covering ${labels.join(", ")}.`;
  }
}

for (const chip of document.querySelectorAll<HTMLButtonElement>("[data-topic-chip]")) {
  chip.addEventListener("click", () => {
    if (!storage) return;
    const id = chip.dataset.topicChip ?? "";
    savePrefs(storage, id === "all" ? [] : toggleTopic(loadPrefs(storage), id));
    apply();
  });
}
apply();
