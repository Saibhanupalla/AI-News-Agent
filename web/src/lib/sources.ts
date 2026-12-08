import publishers from "../../../data/publishers.json";
import type { EditionSource } from "./editions";

const DOMAINS: Record<string, string> = publishers.domains;

// Pre-V2 editions name the feed, not the publisher.
const LEGACY_FEED_NAMES: Record<string, string> = {
  "OpenAI Blog": "OpenAI",
  "Google DeepMind Blog": "Google DeepMind",
  "Hugging Face Blog": "Hugging Face",
  "VentureBeat AI": "VentureBeat",
};
const LEGACY_AGGREGATORS = new Set(["Hacker News Front Page", "Google News: AI"]);

export function publisherForUrl(url: string): string | null {
  let host: string;
  try {
    host = new URL(url).hostname.replace(/^www\./, "").toLowerCase();
  } catch {
    return null;
  }
  const labels = host.split(".");
  for (let start = 0; start < labels.length - 1; start++) {
    const candidate = labels.slice(start).join(".");
    if (candidate in DOMAINS) return DOMAINS[candidate];
  }
  return host || null;
}

export function publisherName(source: EditionSource): string {
  if (LEGACY_AGGREGATORS.has(source.name)) return publisherForUrl(source.url) ?? source.name;
  return LEGACY_FEED_NAMES[source.name] ?? source.name;
}

/** One link per publisher, first URL wins. */
export function outlets(sources: EditionSource[]): EditionSource[] {
  const seen = new Map<string, EditionSource>();
  for (const source of sources) {
    const name = publisherName(source);
    if (!seen.has(name)) seen.set(name, { name, url: source.url });
  }
  return [...seen.values()];
}
