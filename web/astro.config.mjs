// @ts-check
import { defineConfig } from "astro/config";

// Canonical URLs, Open Graph images, RSS and the sitemap need an absolute origin.
const SITE_URL = process.env.SITE_URL || "https://ai-news-agent-5ad.pages.dev";

export default defineConfig({
  site: SITE_URL,
  output: "static",
  trailingSlash: "ignore",
});
