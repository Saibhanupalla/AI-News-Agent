import { readdirSync, readFileSync, existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
import path from "node:path";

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

// DATA_DIR lets tests build against a fixture data tree instead of the live editions.
export const DATA_DIR =
  process.env.DATA_DIR ?? fileURLToPath(new URL("../../../data", import.meta.url));
const EDITIONS_DIR = path.join(DATA_DIR, "editions");

export function listEditionDates(): string[] {
  if (!existsSync(EDITIONS_DIR)) return [];
  return readdirSync(EDITIONS_DIR)
    .filter((name) => name.endsWith(".json"))
    .map((name) => name.replace(".json", ""))
    .sort()
    .reverse();
}

export function loadEdition(date: string): Edition {
  const raw = readFileSync(path.join(EDITIONS_DIR, `${date}.json`), "utf-8");
  return JSON.parse(raw) as Edition;
}

export function latestEdition(): Edition | null {
  const [latest] = listEditionDates();
  return latest ? loadEdition(latest) : null;
}

export const DISPLAY_TIMEZONE = "Asia/Kolkata";
export const DISPLAY_TIMEZONE_LABEL = "IST";

/** "07:02 IST" from a UTC ISO timestamp, or null for pre-V2 editions without one. */
export function formatUpdated(generatedAt: string | null | undefined): string | null {
  if (!generatedAt) return null;
  const when = new Date(generatedAt);
  if (Number.isNaN(when.getTime())) return null;
  const time = when.toLocaleTimeString("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: DISPLAY_TIMEZONE,
  });
  return `${time} ${DISPLAY_TIMEZONE_LABEL}`;
}

export function formatDate(date: string): string {
  return new Date(`${date}T00:00:00Z`).toLocaleDateString("en-US", {
    weekday: "long",
    year: "numeric",
    month: "long",
    day: "numeric",
    timeZone: "UTC",
  });
}
