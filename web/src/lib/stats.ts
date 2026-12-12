import fs from "node:fs";
import path from "node:path";
import { DATA_DIR, allItems, listEditionDates, loadEdition } from "./editions";
import { outlets } from "./sources";
import { allStories } from "./stories";

/** Written by the pipeline (pipeline/run.py `run_stats`) after each daily run. */
export interface RunStats {
  date: string;
  generated_at: string | null;
  feeds: { total: number; with_items: number };
  articles_in: number;
  clusters: number;
  after_freshness: number;
  after_quality: number;
  shipped: number;
  sources: number;
  dropped: Record<string, number>;
  models: string[];
}

export const DROP_LABELS: Record<string, string> = {
  duplicate_url: "Already seen at the same link",
  duplicate_title: "Duplicate headline",
  stale: "Older than the freshness window",
  already_shipped: "Already covered, nothing new",
  evergreen: "Evergreen explainer, not news",
  off_topic: "Not about AI",
  low_quality: "Failed the quality rules",
  source_cap: "Over the per-outlet cap",
  no_new_fact: "An update with no new fact",
  low_reader_value: "Low value to readers",
};

export function loadRunStats(): RunStats | null {
  try {
    return JSON.parse(fs.readFileSync(path.join(DATA_DIR, "stats.json"), "utf8")) as RunStats;
  } catch {
    return null;
  }
}

export interface AllTimeStats {
  editions: number;
  stories: number;
  outlets: number;
  since: string | null;
}

export function allTimeStats(): AllTimeStats {
  const dates = listEditionDates();
  const names = new Set<string>();
  for (const date of dates) {
    for (const item of allItems(loadEdition(date))) {
      for (const source of outlets(item.sources)) names.add(source.name);
    }
  }
  return {
    editions: dates.length,
    stories: allStories().length,
    outlets: names.size,
    since: dates.at(-1) ?? null,
  };
}
