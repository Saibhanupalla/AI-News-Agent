import type { APIRoute } from "astro";
import {
  allItems,
  headlineOf,
  listEditionDates,
  loadEdition,
  shortDate,
} from "../lib/editions";
import { SITE } from "../lib/site";
import { storyHref } from "../lib/stories";
import { absolute, escapeXml } from "../lib/xml";

const FEED_EDITIONS = 30;

export const GET: APIRoute = ({ site }) => {
  const self = absolute("/rss.xml", site);
  const items = listEditionDates()
    .slice(0, FEED_EDITIONS)
    .map((date) => {
      const edition = loadEdition(date);
      const link = absolute(`/edition/${date}/`, site);
      const stories = allItems(edition)
        .map(
          (item) =>
            `<li><a href="${escapeXml(absolute(storyHref(date, item), site))}">${escapeXml(item.title)}</a></li>`
        )
        .join("");
      const headline = headlineOf(edition);
      const html = `<p>${escapeXml(headline)}</p><ol>${stories}</ol>`;
      const published = edition.generated_at
        ? new Date(edition.generated_at)
        : new Date(`${date}T01:30:00Z`);
      return [
        "<item>",
        `<title>${escapeXml(`${shortDate(date)} — ${SITE.name}`)}</title>`,
        `<link>${escapeXml(link)}</link>`,
        `<guid isPermaLink="true">${escapeXml(link)}</guid>`,
        `<pubDate>${published.toUTCString()}</pubDate>`,
        `<description>${escapeXml(html)}</description>`,
        "</item>",
      ].join("");
    });

  const body = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">',
    "<channel>",
    `<title>${escapeXml(SITE.name)}</title>`,
    `<link>${escapeXml(absolute("/", site))}</link>`,
    `<description>${escapeXml(SITE.tagline)}</description>`,
    "<language>en</language>",
    `<atom:link href="${escapeXml(self)}" rel="self" type="application/rss+xml"/>`,
    ...items,
    "</channel>",
    "</rss>",
  ].join("\n");

  return new Response(body, { headers: { "Content-Type": "application/rss+xml; charset=utf-8" } });
};
