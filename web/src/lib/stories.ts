// Stories across editions: one permalink per event, with a dated timeline.
// Grouping mirrors pipeline/story_index.py so the site and the pipeline agree on keys:
// an event is keyed by its first appearance (event_key, or cluster_id before V2), and a
// later item joins it by the same key, a known alias, or a shared source URL.
import {
  allItems,
  listEditionDates,
  loadEdition,
  type EditionItem,
  type EditionSource,
} from "./editions";

export interface Appearance {
  date: string;
  item: EditionItem;
  mustKnow: boolean;
}

export interface Story {
  key: string;
  aliases: string[];
  /** Newest first. */
  appearances: Appearance[];
  latest: EditionItem;
  firstDate: string;
  lastDate: string;
  sources: EditionSource[];
  topicIds: string[];
}

interface Group {
  key: string;
  order: number;
  aliases: string[];
  appearances: Appearance[];
}

function itemKey(item: EditionItem): string {
  return item.event_key || item.cluster_id;
}

function itemUrls(item: EditionItem): string[] {
  return item.sources.map((s) => s.url).filter(Boolean);
}

let cache: { stories: Story[]; byItem: Map<string, string>; byKey: Map<string, Story> } | null =
  null;

function build() {
  const groups = new Map<string, Group>();
  const aliasTo = new Map<string, Group>();
  const urlTo = new Map<string, Group>();
  const byItem = new Map<string, string>();

  for (const date of listEditionDates().slice().reverse()) {
    const edition = loadEdition(date);
    const mustKnowIds = new Set(edition.must_know.map((i) => i.cluster_id));
    for (const item of allItems(edition)) {
      const key = itemKey(item);
      const urls = itemUrls(item);
      let group = groups.get(key) ?? aliasTo.get(key);
      if (!group) {
        const candidates = urls.map((u) => urlTo.get(u)).filter((g): g is Group => !!g);
        group = candidates.sort((a, b) => a.order - b.order)[0];
      }
      if (!group) {
        group = { key, order: groups.size, aliases: [], appearances: [] };
        groups.set(key, group);
      } else if (key !== group.key && !group.aliases.includes(key)) {
        group.aliases.push(key);
        aliasTo.set(key, group);
      }
      for (const url of urls) if (!urlTo.has(url)) urlTo.set(url, group);
      if (!group.appearances.some((a) => a.date === date && a.item.cluster_id === item.cluster_id)) {
        group.appearances.push({ date, item, mustKnow: mustKnowIds.has(item.cluster_id) });
      }
      byItem.set(`${date}/${item.cluster_id}`, group.key);
    }
  }

  const stories: Story[] = [...groups.values()].map((group) => {
    const appearances = group.appearances.slice().reverse();
    const latest = appearances[0].item;
    const seen = new Set<string>();
    const sources: EditionSource[] = [];
    for (const { item } of appearances) {
      for (const source of item.sources) {
        if (seen.has(source.url)) continue;
        seen.add(source.url);
        sources.push(source);
      }
    }
    const topicIds = [...new Set(appearances.flatMap((a) => a.item.topic_ids))];
    return {
      key: group.key,
      aliases: group.aliases,
      appearances,
      latest,
      firstDate: appearances[appearances.length - 1].date,
      lastDate: appearances[0].date,
      sources,
      topicIds,
    };
  });
  const byKey = new Map(stories.map((s) => [s.key, s]));
  return { stories, byItem, byKey };
}

function data() {
  cache ??= build();
  return cache;
}

export function allStories(): Story[] {
  return data().stories;
}

export function storyByKey(key: string): Story | undefined {
  return data().byKey.get(key);
}

/** Permalink keys are used as URL segments; legacy cluster ids and slugs are both safe. */
export function storyHref(date: string, item: EditionItem): string {
  const key = data().byItem.get(`${date}/${item.cluster_id}`) ?? itemKey(item);
  return `/story/${key}/`;
}
