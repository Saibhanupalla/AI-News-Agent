import { readdirSync, readFileSync, existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";
import { decodeEntities } from "./text";
import { DISPLAY_TIMEZONE, DISPLAY_TIMEZONE_LABEL, formatUpdated } from "./timezone";

export interface EditionSource {
  name: string;
  url: string;
}

export interface EditionItem {
  cluster_id: string;
  event_key?: string;
  title: string;
  summary: string;
  why_it_matters: string;
  topic_ids: string[];
  story_type: "news" | "update" | "opinion" | "evergreen";
  update_delta: string;
  sources: EditionSource[];
}

export interface Edition {
  date: string;
  generated_at?: string | null;
  headline?: string;
  intro?: string;
  must_know: EditionItem[];
  sections: Record<string, EditionItem[]>;
  continuing: EditionItem[];
}

export const TOPIC_LABELS: Record<string, string> = {
  "foundation-models": "Foundation models",
  research: "Research",
  "startups-funding": "Startups and funding",
  policy: "Policy and regulation",
  "open-source": "Open source",
  hardware: "Hardware / chips",
  tools: "Tools and products",
  "big-tech": "Big Tech",
};

/** Chip labels: short, in the order readers scan for them. */
export const TOPIC_CHIPS: [string, string][] = [
  ["foundation-models", "Models"],
  ["research", "Research"],
  ["policy", "Policy"],
  ["tools", "Tools"],
  ["startups-funding", "Funding"],
  ["open-source", "Open source"],
  ["hardware", "Hardware"],
  ["big-tech", "Big Tech"],
];

// DATA_DIR lets tests build against a fixture data tree instead of the live editions.
export const DATA_DIR =
  process.env.DATA_DIR ?? fileURLToPath(new URL("../../../data", import.meta.url));
const EDITIONS_DIR = path.join(DATA_DIR, "editions");

/** Newest first. */
export function listEditionDates(): string[] {
  if (!existsSync(EDITIONS_DIR)) return [];
  return readdirSync(EDITIONS_DIR)
    .filter((name) => /^\d{4}-\d{2}-\d{2}\.json$/.test(name))
    .map((name) => name.replace(".json", ""))
    .sort()
    .reverse();
}

const cache = new Map<string, Edition>();

export function loadEdition(date: string): Edition {
  const hit = cache.get(date);
  if (hit) return hit;
  const raw = readFileSync(path.join(EDITIONS_DIR, `${date}.json`), "utf-8");
  const edition = JSON.parse(raw, (key, value) =>
    typeof value === "string" && key !== "url" ? decodeEntities(value) : value,
  ) as Edition;
  cache.set(date, edition);
  return edition;
}

export function latestEdition(): Edition | null {
  const [latest] = listEditionDates();
  return latest ? loadEdition(latest) : null;
}

/** 1-based issue number: the first edition ever published is No. 1. */
export function editionNumber(date: string): number {
  return listEditionDates().slice().reverse().indexOf(date) + 1;
}

export function allItems(edition: Edition): EditionItem[] {
  return [
    ...edition.must_know,
    ...Object.values(edition.sections).flat(),
    ...edition.continuing,
  ];
}

export function headlineOf(edition: Edition): string {
  return (edition.headline || edition.intro || "").trim();
}

const WORDS_PER_MINUTE = 200;

export function readingMinutes(edition: Edition): number {
  const text = [
    headlineOf(edition),
    ...allItems(edition).flatMap((i) => [i.title, i.summary, i.why_it_matters, i.update_delta]),
  ].join(" ");
  const words = text.split(/\s+/).filter(Boolean).length;
  return Math.max(1, Math.round(words / WORDS_PER_MINUTE));
}

export { DISPLAY_TIMEZONE, DISPLAY_TIMEZONE_LABEL, formatUpdated };

function utcDate(date: string): Date {
  return new Date(`${date}T00:00:00Z`);
}

export function formatDate(date: string): string {
  return utcDate(date).toLocaleDateString("en-US", {
    weekday: "long",
    year: "numeric",
    month: "long",
    day: "numeric",
    timeZone: "UTC",
  });
}

/** Masthead parts: { day: "Tuesday", stamp: "08.12" }. */
export function mastheadDate(date: string): { day: string; stamp: string } {
  const d = utcDate(date);
  const day = d.toLocaleDateString("en-GB", { weekday: "long", timeZone: "UTC" });
  const stamp = `${date.slice(8, 10)}.${date.slice(5, 7)}`;
  return { day, stamp };
}

/** "Tue 8 Dec 2026" for titles and compact labels. */
export function shortDate(date: string): string {
  const d = utcDate(date);
  const weekday = d.toLocaleDateString("en-GB", { weekday: "short", timeZone: "UTC" });
  const rest = d.toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: "UTC",
  });
  return `${weekday} ${rest}`;
}

export function monthLabel(date: string): string {
  return utcDate(date).toLocaleDateString("en-GB", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

export function storyAnchor(item: EditionItem): string {
  return `story-${item.cluster_id}`;
}

export interface DaySummary {
  date: string;
  label: string;
  href: string;
  items: { title: string; href: string }[];
}

/** An edition's Must know headlines, for "Previously" and the catch-up strip. */
export function daySummary(date: string): DaySummary {
  const edition = loadEdition(date);
  return {
    date,
    label: shortDate(date),
    href: `/edition/${date}/`,
    items: edition.must_know.map((item) => ({
      title: item.title,
      href: `/edition/${date}/#${storyAnchor(item)}`,
    })),
  };
}
