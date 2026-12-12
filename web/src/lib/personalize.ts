// Pure personalization logic, kept DOM-free so it can be unit-tested in Node.

export const TOPIC_IDS = [
  "foundation-models",
  "research",
  "startups-funding",
  "policy",
  "open-source",
  "hardware",
  "tools",
  "big-tech",
] as const;

// Kept from V1 so returning readers keep their topics.
export const STORAGE_KEY = "ai-briefing-topics";
export const LAST_SEEN_KEY = "brief-last-seen";
export const THEME_KEY = "brief-theme";
export const CATCH_UP_MAX_DAYS = 7;

interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
}

/**
 * null  -> no choice stored yet (show everything)
 * []    -> "All"
 * [...] -> chosen topic ids (unknown ids silently dropped)
 */
export function loadPrefs(storage: StorageLike): string[] | null {
  const raw = storage.getItem(STORAGE_KEY);
  if (raw === null) return null;
  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (id): id is string => typeof id === "string" && (TOPIC_IDS as readonly string[]).includes(id)
    );
  } catch {
    return [];
  }
}

export function savePrefs(storage: StorageLike, ids: string[]): void {
  const valid = ids.filter((id) => (TOPIC_IDS as readonly string[]).includes(id));
  storage.setItem(STORAGE_KEY, JSON.stringify(valid));
}

/** Chip click: toggle one topic. Selecting every topic is the same as "All". */
export function toggleTopic(prefs: string[] | null, id: string): string[] {
  const current = new Set(prefs ?? []);
  if (current.has(id)) current.delete(id);
  else current.add(id);
  const next = TOPIC_IDS.filter((t) => current.has(t));
  return next.length === TOPIC_IDS.length ? [] : [...next];
}

/**
 * Split the edition's section topic ids into visible sections and sections that
 * collapse into "Rest of today". Empty prefs mean the full edition is visible.
 * Must know and Continuing are never passed in here - they are always shown.
 */
export function partitionSections(
  sectionTopicIds: string[],
  prefs: string[] | null
): { visible: string[]; collapsed: string[] } {
  if (prefs === null || prefs.length === 0) {
    return { visible: [...sectionTopicIds], collapsed: [] };
  }
  const chosen = new Set(prefs);
  return {
    visible: sectionTopicIds.filter((id) => chosen.has(id)),
    collapsed: sectionTopicIds.filter((id) => !chosen.has(id)),
  };
}

/** Archive filter: does an edition covering `topics` match the reader's picks? */
export function matchesTopics(topics: string[], prefs: string[] | null): boolean {
  if (prefs === null || prefs.length === 0) return true;
  return topics.some((topic) => prefs.includes(topic));
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/;

export function loadLastSeen(storage: StorageLike): string | null {
  const raw = storage.getItem(LAST_SEEN_KEY);
  return raw && ISO_DATE.test(raw) ? raw : null;
}

/** Only ever moves forward, so opening an old edition doesn't reset "new". */
export function markSeen(storage: StorageLike, date: string): void {
  const previous = loadLastSeen(storage);
  if (!previous || date > previous) storage.setItem(LAST_SEEN_KEY, date);
}

/** Stories are "new" when this edition is newer than the last one the reader saw. */
export function isNewSince(editionDate: string, lastSeen: string | null): boolean {
  return lastSeen !== null && editionDate > lastSeen;
}

/**
 * Editions published after the reader's last visit and before the one on screen,
 * newest first, at most CATCH_UP_MAX_DAYS. First-time readers have nothing to catch up on.
 */
export function missedDates(
  availableDates: string[],
  lastSeen: string | null,
  currentDate: string
): string[] {
  if (lastSeen === null) return [];
  return availableDates
    .filter((d) => d > lastSeen && d < currentDate)
    .sort()
    .reverse()
    .slice(0, CATCH_UP_MAX_DAYS);
}

/** YYYY-MM-DD for `now` in an IANA time zone. */
export function dateInZone(now: Date, timeZone: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(now);
  const get = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return `${get("year")}-${get("month")}-${get("day")}`;
}

/** Days between two ISO dates (b - a). */
export function daysBetween(a: string, b: string): number {
  return Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86_400_000);
}
