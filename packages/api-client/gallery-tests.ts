import { createClient, errorMessage, fetchApi, type Run } from "./index";
import { createGalleryPlayback, type GalleryPlaybackState, type Scenario } from "./gallery-playback";
import type { Overview } from "./observability";

// The Gallery Tests tab. Each scenario is a real run on the offline model, whose fixed replies are RENDER_REPLIES in
// core/src/agent_workbench_core/fake_llm.py. The checks read the page that Next.js or Vue drew, so both share this file.
// To cover a new feature, add a reply there and a scenario with its checks here.

export type CheckResult = { status: "pending" | "passed" | "failed" | "skipped"; detail?: string };
type Check = { id: string; label: string } & (
  // True once any frame of the unfinished reply shows it.
  | { stream: (reply: HTMLElement, run: Run) => boolean }
  // True when it holds, or the reason why not. Retried briefly, because highlighting and popups finish later.
  | { test: (reply: HTMLElement, run: Run) => true | string | Promise<true | string> }
);
export type TestScenario = Scenario & { id: string; checks: readonly Check[] };

const wait = (ms: number) => new Promise(resolve => setTimeout(resolve, ms));
const all = <T extends HTMLElement = HTMLElement>(root: ParentNode, selector: string) => [...root.querySelectorAll<T>(selector)];
const same = (actual: unknown, expected: unknown, what: string): true | string =>
  actual === expected || `${what}: expected ${expected}, found ${actual}`;

// An element counts as visible only if nothing clips or covers its centre.
function hidden(element: HTMLElement) {
  const box = element.getBoundingClientRect();
  const x = box.left + box.width / 2;
  const y = box.top + box.height / 2;
  const hit = document.elementFromPoint(x, y);
  return !box.width || !box.height || !hit || !(element === hit || element.contains(hit));
}

// The pointer comes from outside the window. React ignores an enter event that names one of its own elements as the origin.
function pointer(element: HTMLElement, types: readonly string[]) {
  for (const type of types) element.dispatchEvent(new PointerEvent(type, { bubbles: true, pointerType: "mouse" }));
}

async function runDetailsPopup(reply: HTMLElement): Promise<true | string> {
  const trigger = reply.querySelector<HTMLElement>(".agent-meta-trigger");
  if (!trigger) return "The reply has no run details button";
  trigger.scrollIntoView({ block: "nearest" });
  pointer(trigger, ["pointerover", "pointerenter", "pointermove"]);
  try {
    let problem = "The popup did not open";
    for (let attempt = 0; attempt < 20; attempt += 1) {
      await wait(75);
      const rows = all(document, ".agent-meta-card dd");
      if (!rows.length) continue;
      const clipped = rows.filter(hidden);
      if (!clipped.length) return rows.length >= 4 || `Only ${rows.length} rows are listed`;
      problem = `${clipped.length} of ${rows.length} rows are clipped or covered`;
    }
    return problem;
  } finally {
    pointer(trigger, ["pointerout", "pointerleave"]);
  }
}

// The question moves near the top as its reply begins, before the reply could have pushed it there.
function startsAtTop(reply: HTMLElement, run: Run) {
  const viewport = reply.closest<HTMLElement>('[data-slot="message-scroller-viewport"]');
  const question = reply.previousElementSibling;
  if (!viewport || !question || run.output.length > 120) return false;
  const offset = question.getBoundingClientRect().top - viewport.getBoundingClientRect().top;
  return viewport.scrollTop > 0 && offset >= 0 && offset < 100;
}

const fenceIsOpen = (run: Run) => run.output.split("\n").filter(line => line.startsWith("```")).length % 2 === 1;
const copyButton = (reply: HTMLElement) => reply.querySelector<HTMLButtonElement>('[data-slot="code-block"] button');

export const testScenarios: readonly TestScenario[] = [
  { id: "tests.run-details", title: "Run details on a short reply", prompt: "Rendering test: short reply", checks: [
    { id: "reply", label: "The reply is shown", test: reply => !!reply.querySelector(".typeset")?.textContent?.includes("How can I help?") || "The text is missing" },
    { id: "popup", label: "The details popup is fully visible", test: runDetailsPopup },
  ] },
  { id: "tests.table", title: "Markdown table", prompt: "Rendering test: table", checks: [
    { id: "streaming", label: "The table is drawn while the reply streams", stream: reply => !!reply.querySelector("table tbody td") },
    { id: "cells", label: "Every row and column becomes a cell", test: reply => same(`${all(reply, "tbody tr").length} x ${all(reply, "thead th").length}`, "2 x 4", "Rows and columns") },
    { id: "source", label: "No Markdown source is left", test: reply => !/\|\s*-|\*\*|<br/.test(reply.querySelector(".typeset")?.textContent ?? "") || "Pipes, asterisks or tags are visible" },
    { id: "inline", label: "Line breaks, bold and code work inside cells", test: reply => same(["br", "strong", "code"].filter(tag => reply.querySelector(`td ${tag}`)).join(), "br,strong,code", "Tags in cells") },
    { id: "borders", label: "Rows are separated by a line", test: reply => {
      const cell = reply.querySelector("tbody td");
      return !!cell && parseFloat(getComputedStyle(cell).borderTopWidth) > 0 || "Cells have no border";
    } },
    { id: "width", label: "A wide table scrolls without widening the page", test: reply => {
      const table = reply.querySelector("table");
      if (!table?.parentElement) return "There is no table";
      if (!/auto|scroll/.test(getComputedStyle(table.parentElement).overflowX)) return "The table has no scroll container";
      return document.documentElement.scrollWidth <= window.innerWidth + 1 || "The page scrolls sideways";
    } },
  ] },
  { id: "tests.code", title: "Lists and code", prompt: "Rendering test: lists and code", checks: [
    { id: "position", label: "The conversation moves to this question", stream: startsAtTop },
    { id: "earlier", label: "Earlier messages stay above it", test: reply => same(reply.parentElement?.querySelectorAll('[data-message-id$="-user"]').length, 3, "Questions") },
    { id: "copy-streaming", label: "Copy stays off until the code is complete", stream: (reply, run) => fenceIsOpen(run) && !!copyButton(reply)?.disabled },
    { id: "copy", label: "Copy is on afterwards", test: reply => copyButton(reply)?.disabled === false || "The copy button is missing or disabled" },
    { id: "highlight", label: "The code is highlighted", test: reply => {
      const colors = new Set(all(reply, '[data-slot="code-block"] code span, [data-slot="code-block"] pre span').map(span => getComputedStyle(span).color));
      return colors.size > 1 || "All code has one colour";
    } },
    { id: "lists", label: "Nested and task lists are drawn", test: reply => same(`${all(reply, "ol > li").length}, ${all(reply, "ol ul > li").length}, ${all(reply, "li input[type=checkbox]").length}`, "2, 1, 2", "Numbered, nested and task items") },
    { id: "links", label: "Links open in a new tab", test: reply => same(reply.querySelector<HTMLAnchorElement>(".typeset a")?.target, "_blank", "Link target") },
    { id: "text", label: "Times and :names: stay as written", test: reply => !!reply.querySelector(".typeset")?.textContent?.includes("at 10:30 :smile:.") || "The sentence was changed" },
  ] },
  // The sample image and video come from the internet, so these checks need a connection.
  { id: "tests.media", title: "Images and YouTube", prompt: "Rendering test: images and video", checks: [
    { id: "images", label: "Markdown and HTML images load", test: reply => {
      const images = all<HTMLImageElement>(reply, ".typeset img");
      return same(images.filter(image => image.naturalWidth > 0).length, 2, "Loaded images (this check needs the internet)");
    } },
    { id: "size", label: "An HTML image keeps its width", test: reply => same(reply.querySelector<HTMLImageElement>('.typeset img[alt="Small mark"]')?.offsetWidth, 56, "Width") },
    { id: "videos", label: "Markdown and HTML videos become a player", test: reply =>
      same(all<HTMLIFrameElement>(reply, ".typeset iframe").map(frame => frame.src).join(), Array(2).fill("https://www.youtube-nocookie.com/embed/aqz-KE-bpKQ").join(), "Players") },
    { id: "ratio", label: "The player is 16:9 and fits the reply", test: reply => all(reply, ".typeset iframe").every(frame =>
      frame.offsetWidth > 200 && frame.offsetWidth <= reply.offsetWidth && Math.abs(frame.offsetWidth / frame.offsetHeight - 16 / 9) < .05) || "The size is wrong" },
    { id: "sandbox", label: "The player is sandboxed", test: reply => all<HTMLIFrameElement>(reply, ".typeset iframe").every(frame => frame.sandbox.length > 0) || "There is no sandbox" },
    { id: "link", label: "A YouTube link stays a link", test: reply => same(reply.querySelector(".typeset a")?.textContent, "watch on YouTube", "Link") },
  ] },
  { id: "tests.unsafe", title: "Unsafe HTML", prompt: "Rendering test: unsafe HTML", checks: [
    { id: "script", label: "No script from the reply runs", test: async () => {
      await wait(150);
      return same((window as { __galleryUnsafe?: number }).__galleryUnsafe, undefined, "Script marker");
    } },
    { id: "elements", label: "No script or foreign frame is created", test: reply => same(all(reply, ".typeset script, .typeset iframe").length, 0, "Elements") },
    { id: "attributes", label: "Event handlers and styles are removed", test: reply => same(all(reply, ".typeset [onclick], .typeset [onerror], .typeset b[style]").length, 0, "Elements") },
    { id: "links", label: "No javascript: link is created", test: reply => same(all<HTMLAnchorElement>(reply, ".typeset a").filter(link => /^javascript:/i.test(link.getAttribute("href") ?? "")).length, 0, "Links") },
    { id: "bold", label: "Safe tags still work", test: reply => !!all(reply, ".typeset b, .typeset strong").some(tag => tag.textContent === "bold") || "The bold text is missing" },
    { id: "syntax", label: "Component syntax stays text", test: reply => !!reply.querySelector(".typeset")?.textContent?.includes(":iframe{src=") || "The text is missing" },
  ] },
];

export const testSources = [
  "packages/api-client/gallery-tests.ts",
  "core/src/agent_workbench_core/fake_llm.py",
  "packages/api-client/embeds.ts",
  "apps/ui/next/app/gallery/tests-gallery.tsx",
  "apps/ui/next/components/agent/message-response.tsx",
  "apps/ui/next/components/agent/run-meta.tsx",
  "apps/ui/vue/src/components/agent/TestsGallery.vue",
  "apps/ui/vue/src/components/agent/MessageResponse.vue",
  "apps/ui/vue/src/components/agent/RunMeta.vue",
];

export type TestResults = Record<string, Record<string, CheckResult>>;
export type TestState = GalleryPlaybackState & { results: TestResults };

const pending = (): TestResults => Object.fromEntries(testScenarios.map(({ id, checks }) =>
  [id, Object.fromEntries(checks.map(check => [check.id, { status: "pending" } as CheckResult]))]));

export const initialTestState: TestState = {
  index: 0, playing: false, items: [], error: "", recording: "empty", scenarios: testScenarios, recordings: [], results: pending(),
};

export function testSummary(results: TestResults) {
  const values = Object.values(results).flatMap(checks => Object.values(checks));
  const count = (status: CheckResult["status"]) => values.filter(value => value.status === status).length;
  return { total: values.length, passed: count("passed"), failed: count("failed"), skipped: count("skipped"), pending: count("pending") };
}

export function testReport(state: TestState) {
  const run = state.items.at(-1);
  return JSON.stringify({
    thread_id: run?.thread_id, run_id: run?.id, status: run?.status ?? "idle", revision: run?.revision,
    summary: testSummary(state.results), results: state.results,
  }, null, 2);
}

// Checks one finished reply, retrying each check until it passes or its time is up.
export async function runChecks(checks: readonly Check[], reply: HTMLElement, run: Run, seen: ReadonlySet<string>, streamed: boolean, timeout = 2500) {
  const results: Record<string, CheckResult> = {};
  for (const check of checks) {
    if ("stream" in check) {
      results[check.id] = seen.has(check.id) ? { status: "passed" }
        : streamed ? { status: "failed", detail: "No unfinished frame showed it" }
        : { status: "skipped", detail: "The recording has no unfinished frame" };
      continue;
    }
    const deadline = Date.now() + timeout;
    let outcome: true | string;
    do {
      try {
        outcome = await check.test(reply, run);
      } catch (error) {
        outcome = errorMessage(error);
      }
      if (outcome !== true) await wait(100);
    } while (outcome !== true && Date.now() < deadline);
    results[check.id] = outcome === true ? { status: "passed" } : { status: "failed", detail: outcome };
  }
  return results;
}

// Test runs live in a separate workspace on the server. Only this tab lists them, and a new session clears them.
export function createGalleryTests(baseUrl: string, publish: (state: TestState) => void, options: {
  token?: string;
  navigate?: (step: number) => void;
  initial?: number;
  // The element that holds the conversation of this tab.
  preview: () => HTMLElement | null;
}) {
  const { token, navigate, initial, preview } = options;
  const base = baseUrl.replace(/\/$/, "");
  const client = createClient(base, token, "fake", "tests");
  let state = initialTestState;
  let results = pending();
  let clearing = false;
  let watched = "";
  let streamed = false;
  let seen = new Set<string>();

  const show = () => publish(state = { ...state, results });
  const scenarioOf = (run: Run) => testScenarios.find(scenario => scenario.prompt === run.prompt);
  const replyOf = (run: Run) => preview()?.querySelector<HTMLElement>(`[data-message-id="${run.id}-assistant"]`) ?? null;

  async function request<T>(path: string, method = "GET"): Promise<T> {
    const response = await fetchApi(base + path, {
      method, headers: { "X-Agent-Workspace": "tests", ...(token && { Authorization: `Bearer ${token}` }) },
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  // Looks at the frame that the view has just drawn.
  function watch(run: Run) {
    const scenario = scenarioOf(run);
    if (!scenario || run.status !== "running") return;
    if (watched !== run.id) {
      watched = run.id;
      streamed = false;
      seen = new Set();
      results = { ...results, [scenario.id]: pending()[scenario.id] };
      show();
    }
    if (!run.output) return;
    streamed = true;
    setTimeout(() => {
      const reply = replyOf(run);
      if (!reply || watched !== run.id) return;
      for (const check of scenario.checks) {
        if ("stream" in check && !seen.has(check.id) && check.stream(reply, run)) seen.add(check.id);
      }
    }, 60);
  }

  async function settled(run: Run) {
    const scenario = scenarioOf(run);
    if (!scenario) return;
    // Let the last streamed frame and the finished one reach the page.
    await wait(100);
    const reply = replyOf(run);
    const outcome = reply
      ? await runChecks(scenario.checks, reply, run, watched === run.id ? seen : new Set(), watched === run.id && streamed)
      : Object.fromEntries(scenario.checks.map(check => [check.id, { status: "failed", detail: "The reply is not on screen" } as CheckResult]));
    watched = "";
    results = { ...results, [scenario.id]: outcome };
    show();
  }

  const playback = createGalleryPlayback(client, next => {
    state = { ...next, results };
    publish(state);
    const run = next.playing ? next.items.at(-1) : undefined;
    if (run) watch(run);
  }, navigate, initial, { key: "workbench.gallery.tests.v1", scenarios: testScenarios, keep: 2, latest: true, settled });

  function reset() {
    results = pending();
    watched = "";
  }

  return {
    ...playback,
    overview: () => request<Overview>("/observability"),
    runDetail: (id: string) => request<Run>(`/runs/${id}`),
    async newSession() {
      if (clearing) return;
      clearing = true;
      playback.pause();
      try {
        const { sessions } = await request<Overview>("/observability");
        // A session that is already gone needs no clearing.
        await Promise.allSettled(sessions.map(session => request(`/sessions/${session.id}`, "DELETE")));
        reset();
        playback.newSession();
      } catch (error) {
        state = { ...state, error: errorMessage(error) };
        show();
      } finally {
        clearing = false;
      }
    },
    openRecording(id: string) {
      reset();
      playback.openRecording(id);
    },
  };
}
export type GalleryTests = ReturnType<typeof createGalleryTests>;
