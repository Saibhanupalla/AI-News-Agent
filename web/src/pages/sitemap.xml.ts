import type { APIRoute } from "astro";
import { listEditionDates } from "../lib/editions";
import { allStories } from "../lib/stories";
import { absolute, escapeXml } from "../lib/xml";

const STATIC_PAGES = ["/", "/archive/", "/search/", "/how-it-works/"];

export const GET: APIRoute = ({ site }) => {
  const [latest] = listEditionDates();
  const entries: [string, string | undefined][] = [
    ...STATIC_PAGES.map((page): [string, string | undefined] => [page, latest]),
    ...listEditionDates().map((date): [string, string] => [`/edition/${date}/`, date]),
    ...allStories().map((story): [string, string] => [`/story/${story.key}/`, story.lastDate]),
  ];
  const urls = entries.map(
    ([page, lastmod]) =>
      `<url><loc>${escapeXml(absolute(page, site))}</loc>${lastmod ? `<lastmod>${lastmod}</lastmod>` : ""}</url>`
  );
  const body = [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ...urls,
    "</urlset>",
  ].join("\n");
  return new Response(body, { headers: { "Content-Type": "application/xml; charset=utf-8" } });
};
