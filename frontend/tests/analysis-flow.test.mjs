import assert from "node:assert/strict";
import fs from "node:fs";
import { createRequire } from "node:module";
import { test, afterEach } from "node:test";

const require = createRequire(new URL("../package.json", import.meta.url));
const ts = require("typescript");
const compile = (text) => ts.transpileModule(text, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const api = await import("data:text/javascript;base64," + Buffer.from(compile(
  fs.readFileSync(new URL("../src/services/api.ts", import.meta.url), "utf8")
)).toString("base64"));
const appText = fs.readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8");
const tree = ts.createSourceFile("App.tsx", appText, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
const originalFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = originalFetch; });

// Execute the actual production functions, not copied polling/handler logic.
// React setters and storage are mocked here; mounted React is covered separately.
function productionFunction(name, deps) {
  let expression;
  function visit(node) {
    if (ts.isVariableDeclaration(node) && node.name.getText(tree) === name) expression = node.initializer.getText(tree);
    if (ts.isFunctionDeclaration(node) && node.name?.text === name) expression = node.getText(tree);
    if (name === "restoreEffect" && ts.isCallExpression(node) && node.expression.getText(tree) === "useEffect"
      && node.arguments[0].getText(tree).includes("readActiveDataset")) expression = node.arguments[0].getText(tree);
    ts.forEachChild(node, visit);
  }
  visit(tree);
  assert.ok(expression, name);
  return new Function("env", `with(env) { ${compile("const fn = " + expression)}; return fn; }`)(deps);
}
function storage() {
  const items = new Map();
  return { getItem: (key) => items.get(key) ?? null, setItem: (key, value) => items.set(key, value) };
}
function environment() {
  const state = { messages: [], busy: false, dataset: null };
  const env = {
    ...api, AbortController, ACTIVE_DATASET_KEY: "mrclean-active-dataset",
    sessionStorage: storage(), localStorage: storage(),
    datasetRequest: { current: null }, datasetIdRef: { current: null },
    columnAbort: { current: null }, uploadPending: { current: false },
    fileInputRef: { current: null },
    leakageGeneration: { current: 0 }, decisionRevisions: { current: {} }, columnRequest: { current: 0 },
    setTimeout: (fn) => setTimeout(fn, 0), clearTimeout,
    setBusy: (value) => { state.busy = value; },
    setDataset: (value) => { state.dataset = value; },
    setOpenId: (value) => { state.openId = value; },
    setStatusMessage: (value) => { state.messages.push(value); },
    setDecisions: (value) => { state.decisions = value; },
    setActiveCategory() {}, setBulkMessage() {}, setInspectingColumns() {},
  };
  for (const name of ["beginDatasetRequest", "waitForNextPoll", "readWithRetry", "pollUntilReady", "openDataset", "readActiveDataset", "restoreEffect"])
    env[name] = productionFunction(name, env);
  return { env, state };
}
const report = {
  total_records: 3, exact_duplicates: [[1, 2]], label_conflicts: [], missing_values: [],
  formatting_issues: [], class_balance: { positive: { count: 3, percent: 100 } },
  similar_pairs: [], semantic_pairs: [], similar_groups: [], group_label_conflicts: [], leakage: "not evaluated",
};
const health = {
  total_records: 3, exact_duplicates: { rows: 2, percent: 66.67 },
  similar_candidates: { rows: 0, percent: 0 }, missing_cells: 0,
  label_conflicts: { rows: 0, percent: 0 }, possible_leakage: null,
  class_balance: report.class_balance, script_distribution: {}, recommended_actions: [],
};
function results(path) {
  if (path.endsWith("/health")) return Response.json(health);
  if (path.endsWith("/analysis")) return Response.json(report);
  if (path.endsWith("/splits")) return Response.json({});
  if (path.endsWith("/issues_report.csv")) return new Response(
    'row,issue,related_rows,text,label,action,new_label\n1,exact duplicate,2,வணக்கம்,positive,,\n2,exact duplicate,1,வணக்கம்,positive,,\n');
  throw new Error("Unexpected request " + path);
}

test("production polling follows queued -> running -> done and loads actual result bodies", async () => {
  const { env, state } = environment();
  const statuses = ["queued", "running", "done"], paths = [];
  globalThis.fetch = async (path) => {
    paths.push(path);
    assert.equal(JSON.parse(env.sessionStorage.getItem(env.ACTIVE_DATASET_KEY)).id, "accepted-id");
    return path.endsWith("/status") ? Response.json({ status: statuses.shift(), error: null }) : results(path);
  };
  await env.openDataset({ id: "accepted-id" });
  assert.equal(statuses.length, 0);
  assert.equal(state.busy, false);
  assert.equal(state.dataset.id, "accepted-id");
  assert.deepEqual(state.dataset.analysis, report);
  assert.deepEqual(state.dataset.health, health);
  assert.equal(state.dataset.byRow[1].text, "வணக்கம்");
  assert.deepEqual(state.dataset.clustersByCategory.dup[0].allRows, [1, 2]);
  assert.equal(paths.length, 7);
  assert.ok(state.messages.some((m) => m.text.includes("Loading results")));
});

test("failed jobs stop polling, release controls and preserve the ID for retry", async () => {
  const { env, state } = environment();
  globalThis.fetch = async () => Response.json({ status: "failed", error: "Invalid text column" });
  await env.openDataset({ id: "failed-id" });
  assert.equal(state.busy, false);
  assert.equal(state.dataset, null);
  assert.match(state.messages.at(-1).text, /Invalid text column.*failed-id.*retry/);
  assert.equal(state.messages.at(-1).error, true);
  assert.equal(env.readActiveDataset().id, "failed-id");
});

test("status API errors, unknown statuses, result errors and body failures are visible", async () => {
  for (const failure of ["status", "unknown", "results", "body", "network"]) {
    const { env, state } = environment();
    globalThis.fetch = async (path) => {
      if (failure === "network") throw new TypeError("Failed to fetch");
      if (path.endsWith("/status")) {
        if (failure === "status") return Response.json({ detail: "Status unavailable" }, { status: 503 });
        return Response.json({ status: failure === "unknown" ? "completed" : "done", error: null });
      }
      if (path.endsWith("/analysis")) {
        if (failure === "results") return Response.json({ detail: "Analysis unavailable" }, { status: 503 });
        if (failure === "body") return new Response("{broken json");
      }
      return results(path);
    };
    await env.openDataset({ id: failure });
    assert.equal(state.busy, false, failure);
    assert.equal(state.messages.at(-1).error, true, failure);
    assert.equal(env.readActiveDataset().id, failure);
    assert.equal(state.dataset, null);
  }
});

test("late result loading cannot publish an old dashboard or clear newer busy state", async () => {
  const { env, state } = environment(), loads = [];
  env.getDatasetStatus = async () => ({ status: "done", error: null });
  env.loadFullDataset = (id) => new Promise((resolve) => loads.push({ id, resolve }));
  const first = env.openDataset({ id: "old" });
  for (let i = 0; i < 50 && loads.length < 1; i++) await new Promise((r) => setTimeout(r, 0));
  assert.equal(loads.length, 1);
  const second = env.openDataset({ id: "new" });
  for (let i = 0; i < 50 && loads.length < 2; i++) await new Promise((r) => setTimeout(r, 0));
  assert.equal(loads.length, 2);
  globalThis.fetch = async (path) => results(path);
  loads[0].resolve(await api.loadFullDataset("old"));
  await first;
  assert.equal(state.dataset, null);
  assert.equal(state.busy, true);
  assert.match(state.messages.at(-1).text, /new/);
  loads[1].resolve(await api.loadFullDataset("new"));
  await second;
  assert.equal(state.dataset.id, "new");
  assert.equal(state.busy, false);
});

test("temporary status and result errors retry boundedly without resubmitting analysis", async () => {
  const { env, state } = environment();
  let statuses = 0, analyses = 0;
  globalThis.fetch = async (path, init) => {
    assert.notEqual(init.method, "POST");
    if (path.endsWith("/status")) {
      statuses++;
      if (statuses === 1) return Response.json({ detail: "Temporary database outage" }, { status: 503 });
      return Response.json({ status: "done", error: null });
    }
    if (path.endsWith("/analysis") && ++analyses === 1)
      return Response.json({ detail: "Temporary result outage" }, { status: 502 });
    return results(path);
  };
  await env.openDataset({ id: "retry-id" });
  assert.equal(statuses, 2);
  assert.equal(analyses, 2);
  assert.equal(state.dataset.id, "retry-id");
  assert.equal(state.busy, false);
});

test("retries stop after three failed reads and permanent errors are not retried", async () => {
  for (const code of [503, 404]) {
    const { env, state } = environment(); let requests = 0;
    globalThis.fetch = async () => { requests++; return Response.json({ detail: "Unavailable" }, { status: code }); };
    await env.openDataset({ id: "preserved" });
    assert.equal(requests, code === 503 ? 3 : 1);
    assert.equal(state.busy, false);
    assert.equal(state.messages.at(-1).error, true);
    assert.equal(env.readActiveDataset().id, "preserved");
  }
});

test("monitoring deadline pauses the UI without failing or forgetting a long-running job", async () => {
  const { env, state } = environment(); let now = 0, calls = 0;
  env.Date = { now: () => now };
  env.getDatasetStatus = async () => {
    calls++; now += 15 * 60 * 1000;
    return { status: "running", error: null, progress: { stage: "Comparing records", elapsed_seconds: 42 } };
  };
  await env.openDataset({ id: "long-job" });
  assert.equal(calls, 1);
  assert.equal(state.busy, false);
  assert.match(state.messages.at(-1).text, /monitoring paused.*may still be running/);
  assert.ok(state.messages.some((m) => m.text.includes("Comparing records") && m.text.includes("42s elapsed")));
  assert.equal(env.readActiveDataset().id, "long-job");
});

test("synchronous duplicate Analyze clicks create only one job", async () => {
  const { env, state } = environment(); let accept, submissions = 0;
  Object.assign(env, { busy: false, inspectingColumns: false, file: new File(["text,label"], "input.csv"),
    columns: ["text", "label"], textCol: "text", labelCol: "label", splitCol: "", minhash: false, semantic: false });
  env.uploadDataset = () => { submissions++; return new Promise((resolve) => { accept = resolve; }); };
  env.handleAnalyze = productionFunction("handleAnalyze", env);
  globalThis.fetch = async (path) => path.endsWith("/status") ? Response.json({ status: "done", error: null }) : results(path);
  const first = env.handleAnalyze();
  await env.handleAnalyze();
  assert.equal(submissions, 1);
  accept({ id: "single-job", status: "queued" });
  await first;
  assert.equal(state.dataset.id, "single-job");
  assert.equal(env.uploadPending.current, false);
});

test("old A -> B -> A successes and errors cannot overwrite the current request", async () => {
  const { env, state } = environment(), pending = [];
  env.getDatasetStatus = () => new Promise((resolve, reject) => pending.push({ resolve, reject }));
  const oldA = env.openDataset({ id: "A" });
  const oldB = env.openDataset({ id: "B" });
  const newA = env.openDataset({ id: "A" });
  globalThis.fetch = async (path) => results(path);
  pending[2].resolve({ status: "done" });
  await newA;
  const message = state.messages.at(-1);
  pending[0].resolve({ status: "done" });
  pending[1].reject(new Error("Late B error"));
  await Promise.all([oldA, oldB]);
  assert.equal(state.dataset.id, "A");
  assert.equal(state.messages.at(-1), message);
  assert.equal(state.busy, false);
});

test("cleanup aborts reads and recreation resumes the saved ID, including StrictMode setup", async () => {
  const first = environment();
  const pendingReads = [];
  first.env.getDatasetStatus = () => new Promise((resolve) => { pendingReads.push(resolve); });
  const pending = first.env.openDataset({ id: "resume-id", labelColumn: "Mood" });
  const request = first.env.datasetRequest.current;
  const cleanup = first.env.restoreEffect();
  cleanup();
  assert.equal(request.signal.aborted, true);
  for (const finish of pendingReads) finish({ status: "done" });
  await pending;
  // The initial pending read can be an implementation that ignores AbortSignal;
  // identity checks still prevent it from updating the unmounted component.
  const second = environment();
  second.env.sessionStorage = first.env.sessionStorage;
  globalThis.fetch = async (path) => path.endsWith("/status")
    ? Response.json({ status: "done", error: null }) : results(path);
  const stop = second.env.restoreEffect();
  for (let i = 0; i < 50 && !second.state.dataset; i++) await new Promise((r) => setTimeout(r, 2));
  assert.equal(second.state.dataset.id, "resume-id");
  assert.equal(second.state.busy, false);
  assert.equal(first.state.dataset, null);
  stop();
});

test("effect replay resumes an accepted job before restoring an interrupted file inspection", async () => {
  const { env, state } = environment();
  env.sessionStorage.setItem(env.ACTIVE_DATASET_KEY, JSON.stringify({ id: "accepted" }));
  env.datasetIdRef.current = "accepted";
  env.fileInputRef.current = { files: [new File(["text,label"], "old.csv")] };
  env.columnAbort.current = new AbortController(); env.columnAbort.current.abort();
  let inspected = false;
  env.handleFileSelection = async () => { inspected = true; };
  globalThis.fetch = async (path) => path.endsWith("/status") ? Response.json({ status: "done", error: null }) : results(path);
  const cleanup = env.restoreEffect();
  for (let i = 0; i < 50 && !state.dataset; i++) await new Promise((r) => setTimeout(r, 2));
  assert.equal(state.dataset.id, "accepted");
  assert.equal(inspected, false);
  assert.equal(state.busy, false);
  cleanup();
});

test("request deadlines cover stalled response bodies and cancellation reaches fetch", async () => {
  const realTimeout = globalThis.setTimeout;
  try {
    globalThis.setTimeout = (fn, delay, ...args) => realTimeout(fn, delay === 30_000 ? 10 : delay, ...args);
    globalThis.fetch = async (path, init) => new Response(new ReadableStream({
      start(controller) {
        init.signal.addEventListener("abort", () => controller.error(init.signal.reason), { once: true });
      },
    }));
    await assert.rejects(api.getDatasetStatus("slow"), /Request timed out.*slow.*retry/);
    const controller = new AbortController();
    const pending = api.getDatasetStatus("cancelled", controller.signal);
    controller.abort();
    await assert.rejects(pending, { name: "AbortError" });
  } finally {
    globalThis.setTimeout = realTimeout;
  }
});

test("malformed issue reports fail visibly before non-finite IDs reach clustering", async () => {
  for (const csv of ["<html>unexpected API response</html>",
    "row,issue,related_rows,text,label\nNaN,exact duplicate,,hello,pos\n",
    "row,issue,related_rows,text,label\n1,exact duplicate,Infinity,hello,pos\n",
    "row,issue,related_rows,text,label\n1,exact duplicate\n"]) {
    globalThis.fetch = async (path) => path.endsWith("/issues_report.csv") ? new Response(csv) : results(path);
    await assert.rejects(api.loadFullDataset("corrupt-report"), /invalid/);
  }
});
