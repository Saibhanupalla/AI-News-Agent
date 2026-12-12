// Search over story pages using the Pagefind index built after `astro build`.
interface PagefindResultData {
  url: string;
  excerpt: string;
  meta: { title?: string; date?: string };
}
interface Pagefind {
  init(): Promise<void>;
  debouncedSearch(
    query: string,
    options?: object,
    ms?: number
  ): Promise<{ results: { data(): Promise<PagefindResultData> }[] } | null>;
}

const MAX_RESULTS = 25;
const PAGEFIND_URL = "/pagefind/pagefind.js";

const form = document.querySelector<HTMLFormElement>("[data-search-form]");
const input = document.querySelector<HTMLInputElement>("[data-search-input]");
const list = document.querySelector<HTMLOListElement>("[data-search-results]");
const status = document.querySelector<HTMLElement>("[data-search-status]");
const empty = document.querySelector<HTMLElement>("[data-search-empty]");
const emptyQuery = document.querySelector<HTMLElement>("[data-search-empty-query]");
const unavailable = document.querySelector<HTMLElement>("[data-search-unavailable]");

let pagefind: Promise<Pagefind> | null = null;

function load(): Promise<Pagefind> {
  pagefind ??= import(/* @vite-ignore */ PAGEFIND_URL).then(async (mod: Pagefind) => {
    await mod.init();
    return mod;
  });
  return pagefind;
}

function resultItem(data: PagefindResultData): HTMLLIElement {
  const li = document.createElement("li");
  li.className = "result";
  const link = document.createElement("a");
  link.className = "result__title";
  link.href = data.url;
  link.textContent = data.meta.title ?? data.url;
  const heading = document.createElement("h2");
  heading.append(link);
  const excerpt = document.createElement("p");
  excerpt.className = "result__excerpt";
  // Pagefind escapes page text and only adds <mark> around matches.
  excerpt.innerHTML = data.excerpt;
  li.append(heading);
  if (data.meta.date) {
    const date = document.createElement("p");
    date.className = "result__date meta";
    date.textContent = data.meta.date;
    li.append(date);
  }
  li.append(excerpt);
  return li;
}

async function run(query: string): Promise<void> {
  if (!list || !status || !empty) return;
  const trimmed = query.trim();
  const url = new URL(location.href);
  if (trimmed) url.searchParams.set("q", trimmed);
  else url.searchParams.delete("q");
  history.replaceState(null, "", url);

  if (!trimmed) {
    list.replaceChildren();
    empty.hidden = true;
    status.textContent = "";
    return;
  }

  let engine: Pagefind;
  try {
    engine = await load();
  } catch {
    if (unavailable) unavailable.hidden = false;
    return;
  }
  const search = await engine.debouncedSearch(trimmed, {}, 200);
  if (search === null) return;
  const results = await Promise.all(search.results.slice(0, MAX_RESULTS).map((r) => r.data()));
  if (input && input.value.trim() !== trimmed) return;

  list.replaceChildren(...results.map(resultItem));
  empty.hidden = results.length > 0;
  if (emptyQuery) emptyQuery.textContent = trimmed;
  const total = search.results.length;
  status.textContent =
    total === 0
      ? `No stories match “${trimmed}”.`
      : `${total} ${total === 1 ? "story" : "stories"}${total > MAX_RESULTS ? `, showing the first ${MAX_RESULTS}` : ""}.`;
}

if (form && input) {
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    void run(input.value);
  });
  input.addEventListener("input", () => void run(input.value));
  const initial = new URLSearchParams(location.search).get("q");
  if (initial) {
    input.value = initial;
    void run(initial);
  }
}
