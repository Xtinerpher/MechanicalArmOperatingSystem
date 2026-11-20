import { computed, onBeforeUnmount, ref } from "vue";
import { BATCH_STATES, type BatchState, type HistoryQuery } from "../domain";

export type Workspace = "run" | "inspect" | "records";
export interface ViewContext {
  view: Workspace;
  record: string;
  inspectTab: "devices" | "vision";
  query: HistoryQuery;
}
const validId = (value: string | null) =>
  value && /^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$/.test(value) ? value : "";

export function parseViewContext(url: URL): ViewContext {
  const p = url.searchParams;
  const view = p.get("view");
  const page = Number(p.get("page") || 1);
  return {
    view:
      view === "inspect" || view === "records" || view === "run"
        ? view
        : url.pathname.replace(/\/$/, "") === "/records"
          ? "records"
          : "run",
    record: validId(p.get("record")),
    inspectTab: p.get("inspectTab") === "vision" ? "vision" : "devices",
    query: {
      search: (p.get("search") || "").slice(0, 128),
      from: /^\d{4}-\d{2}-\d{2}$/.test(p.get("from") || "")
        ? p.get("from")!
        : "",
      to: /^\d{4}-\d{2}-\d{2}$/.test(p.get("to") || "") ? p.get("to")! : "",
      state: BATCH_STATES.includes(p.get("state") as BatchState)
        ? (p.get("state") as BatchState)
        : "",
      anomaly: p.get("anomaly") === "true",
      page:
        Number.isSafeInteger(page) && page > 0 && page <= 100000000 ? page : 1,
      page_size: 4,
    },
  };
}

/** Serialize only viewing state. Credentials and review notes never belong in links. */
export function viewUrl(context: ViewContext, demo: boolean): string {
  const p = new URLSearchParams();
  if (demo) p.set("demo", "1");
  p.set("view", context.view);
  if (context.record) p.set("record", context.record);
  if (context.inspectTab === "vision") p.set("inspectTab", "vision");
  for (const key of ["search", "from", "to", "state"] as const)
    if (context.query[key]) p.set(key, context.query[key]);
  if (context.query.anomaly) p.set("anomaly", "true");
  if (context.query.page > 1) p.set("page", String(context.query.page));
  return `/?${p}`;
}

export function useViewContext() {
  const demo = new URL(location.href).searchParams.get("demo") === "1";
  const context = ref(parseViewContext(new URL(location.href)));
  function update(change: Partial<ViewContext>, replace = false) {
    context.value = { ...context.value, ...change };
    const url = viewUrl(context.value, demo);
    if (location.pathname + location.search !== url)
      history[replace ? "replaceState" : "pushState"]({}, "", url);
  }
  function pop() {
    context.value = parseViewContext(new URL(location.href));
  }
  window.addEventListener("popstate", pop);
  onBeforeUnmount(() => window.removeEventListener("popstate", pop));
  return {
    context,
    view: computed(() => context.value.view),
    update,
    href: (view: Workspace) =>
      viewUrl({ ...context.value, view, record: "" }, demo),
    navigate: (view: Workspace) => update({ view, record: "" }),
    setQuery: (query: HistoryQuery) => update({ query }, true),
  };
}
