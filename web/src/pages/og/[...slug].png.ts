import type { APIRoute, GetStaticPaths } from "astro";
import {
  TOPIC_LABELS,
  allItems,
  editionNumber,
  headlineOf,
  listEditionDates,
  loadEdition,
  mastheadDate,
  shortDate,
} from "../../lib/editions";
import { SITE } from "../../lib/site";
import { outlets } from "../../lib/sources";
import { allStories } from "../../lib/stories";
import { defaultCard, editionCard, renderPng, storyCard } from "../../og/render";

type Card = Parameters<typeof renderPng>[0];

export const getStaticPaths = (() => {
  const paths: { params: { slug: string }; props: { card: Card } }[] = [
    { params: { slug: "default" }, props: { card: defaultCard(SITE.headline, SITE.schedule) } },
  ];
  for (const date of listEditionDates()) {
    const edition = loadEdition(date);
    const { day, stamp } = mastheadDate(date);
    const count = allItems(edition).length;
    paths.push({
      params: { slug: `edition/${date}` },
      props: {
        card: editionCard({
          day,
          stamp,
          headline: headlineOf(edition) || "A quiet day.",
          meta: `Edition No. ${editionNumber(date)} · ${count} ${count === 1 ? "story" : "stories"} · ${shortDate(date)}`,
        }),
      },
    });
  }
  for (const story of allStories()) {
    const topic = story.topicIds.map((t) => TOPIC_LABELS[t]).find(Boolean) ?? "Story";
    const outletCount = outlets(story.sources).length;
    const days = story.appearances.length;
    const span = days > 1 ? `${days} editions` : shortDate(story.lastDate);
    paths.push({
      params: { slug: `story/${story.key}` },
      props: {
        card: storyCard({
          title: story.latest.title,
          kicker: topic,
          meta: `${outletCount === 1 ? "Single source" : `Covered by ${outletCount} outlets`} · ${span}`,
        }),
      },
    });
  }
  return paths;
}) satisfies GetStaticPaths;

export const GET: APIRoute = async ({ props }) => {
  const png = await renderPng((props as { card: Card }).card);
  return new Response(png, { headers: { "Content-Type": "image/png" } });
};
