// Build-time social images (1200x630 PNG) in the site's typography.
// Satori needs static WOFF/TTF fonts, so these are separate from the WOFF2 web fonts.
import { readFileSync } from "node:fs";
import path from "node:path";
import { Resvg } from "@resvg/resvg-js";
import satori from "satori";

const WIDTH = 1200;
const HEIGHT = 630;
const PAPER = "#F5F4F0";
const INK = "#111110";
const MUTED = "#5F5B52";
const ACCENT = "#1F3BFF";

// Resolved from the build's working directory (web/): bundled chunks move import.meta.url.
const FONT_DIR = path.resolve(process.cwd(), "src/og/fonts");

function font(file: string): Buffer {
  return readFileSync(path.join(FONT_DIR, file));
}

let fonts: Parameters<typeof satori>[1]["fonts"] | null = null;
function loadFonts() {
  fonts ??= [
    { name: "Anton", data: font("anton-latin-400-normal.woff"), weight: 400, style: "normal" },
    {
      name: "Newsreader",
      data: font("newsreader-latin-400-normal.woff"),
      weight: 400,
      style: "normal",
    },
    {
      name: "Newsreader",
      data: font("newsreader-latin-400-italic.woff"),
      weight: 400,
      style: "italic",
    },
    { name: "Inter", data: font("inter-latin-400-normal.woff"), weight: 400, style: "normal" },
    { name: "Inter", data: font("inter-latin-600-normal.woff"), weight: 600, style: "normal" },
  ];
  return fonts;
}

type Child = Node | string | null | false;
interface Node {
  type: string;
  props: { style?: Record<string, unknown>; children?: Child | Child[] };
}

function h(style: Record<string, unknown>, ...children: Child[]): Node {
  return { type: "div", props: { style: { display: "flex", ...style }, children } };
}

/** Keeps long titles inside the frame; Satori has no reliable multi-line ellipsis. */
export function clip(text: string, max: number): string {
  const clean = text.replace(/\s+/g, " ").trim();
  if (clean.length <= max) return clean;
  const cut = clean.slice(0, max - 1);
  return `${cut.slice(0, cut.lastIndexOf(" ") > max * 0.6 ? cut.lastIndexOf(" ") : cut.length)}…`;
}

function wordmark(size: number): Node {
  return h(
    { alignItems: "flex-end", gap: size * 0.12 },
    h(
      { fontFamily: "Anton", fontSize: size, lineHeight: 1, letterSpacing: 0.5, color: INK },
      "THE DAILY BRIEF"
    ),
    h({ width: size * 0.26, height: size * 0.26, background: ACCENT, marginBottom: size * 0.1 })
  );
}

function frame(kicker: string, body: Node, footer: string): Node {
  return h(
    {
      width: WIDTH,
      height: HEIGHT,
      boxSizing: "border-box",
      flexDirection: "column",
      background: PAPER,
      color: INK,
      padding: "52px 64px 48px",
      fontFamily: "Inter",
    },
    h(
      {
        justifyContent: "space-between",
        alignItems: "flex-end",
        paddingBottom: 22,
        borderBottom: `3px solid ${INK}`,
      },
      wordmark(40),
      h(
        { fontSize: 20, fontWeight: 600, letterSpacing: 3, color: ACCENT },
        kicker.toUpperCase()
      )
    ),
    h({ flexGrow: 1, flexDirection: "column", justifyContent: "center" }, body),
    h(
      {
        justifyContent: "space-between",
        paddingTop: 18,
        borderTop: `1px solid ${INK}`,
        fontSize: 22,
        color: MUTED,
      },
      h({}, footer),
      h({}, "Free · open source · updated daily")
    )
  );
}

export interface EditionCard {
  day: string;
  stamp: string;
  headline: string;
  meta: string;
}

export function editionCard({ day, stamp, headline, meta }: EditionCard): Node {
  return frame(
    "Today in AI",
    h(
      { flexDirection: "column", gap: 26 },
      h(
        { fontFamily: "Anton", fontSize: 150, lineHeight: 0.9, letterSpacing: -1 },
        `${day.toUpperCase()} ${stamp}`
      ),
      h(
        {
          fontFamily: "Newsreader",
          fontStyle: "italic",
          fontSize: 44,
          lineHeight: 1.15,
          maxWidth: 1040,
        },
        clip(headline, 140)
      )
    ),
    meta
  );
}

export interface StoryCard {
  title: string;
  kicker: string;
  meta: string;
}

export function storyCard({ title, kicker, meta }: StoryCard): Node {
  const text = clip(title, 120);
  const size = text.length > 80 ? 60 : text.length > 45 ? 70 : 84;
  return frame(
    kicker,
    h(
      { gap: 36, alignItems: "flex-start" },
      h({ width: 14, height: size * 2.1, background: ACCENT, marginTop: size * 0.18 }),
      h(
        { fontFamily: "Newsreader", fontSize: size, lineHeight: 1.08, maxWidth: 1010 },
        text
      )
    ),
    meta
  );
}

export function defaultCard(headline: string, footer: string): Node {
  return frame(
    "Daily AI briefing",
    h(
      { gap: 36, alignItems: "flex-start" },
      h({ width: 14, height: 180, background: ACCENT, marginTop: 14 }),
      h(
        { fontFamily: "Newsreader", fontSize: 88, lineHeight: 1.04, maxWidth: 1010 },
        headline
      )
    ),
    footer
  );
}

export async function renderPng(node: Node): Promise<Uint8Array> {
  // Satori's element type is React's; the plain object shape is what it reads.
  const svg = await satori(node as unknown as Parameters<typeof satori>[0], {
    width: WIDTH,
    height: HEIGHT,
    fonts: loadFonts(),
  });
  return new Resvg(svg, { fitTo: { mode: "width", value: WIDTH } }).render().asPng();
}
