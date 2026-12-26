import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import { createRequire } from "node:module";
import { test } from "node:test";

const require = createRequire(new URL("../package.json", import.meta.url));
const ts = require("typescript");
const compile = (text) => ts.transpileModule(text, {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext },
}).outputText;

function component(file) {
  const source = fs.readFileSync(new URL("../src/" + file, import.meta.url), "utf8");
  return ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
}
const app = component("App.tsx");
const actions = component("components/dashboard/ReviewActions.tsx");

function callable(tree, name, dependencies) {
  let initializer;
  function visit(node) {
    if (ts.isVariableDeclaration(node) && node.name.getText(tree) === name) initializer = node.initializer;
    if (name === "effect" && ts.isCallExpression(node) && node.expression.getText(tree) === "useEffect") {
      initializer = node.arguments[0];
    }
    ts.forEachChild(node, visit);
  }
  visit(tree);
  assert.ok(initializer, name + " exists");
  return new Function(...Object.keys(dependencies), compile("const fn=" + initializer.getText(tree)) + ";return fn")(
    ...Object.values(dependencies));
}

function leakage() {
  const state = { decisions: {}, messages: [], pending: [] };
  const dependencies = {
    dataset: { id: "A", byRow: { 1: {}, 2: {}, 3: {} } }, datasetIdRef: { current: "A" },
    leakageGeneration: { current: 0 }, testSplitRef: { current: "test" },
    decisionRevisions: { current: {} }, decisionRevision: { current: 0 },
    setTestSplitName: (value) => { state.test = value; },
    setDecisions: (update) => { state.decisions = update(state.decisions); },
    setBulkMessage: (value) => state.messages.push(value), localStorage: { setItem() {} },
    getLeakageRemovals: (id, split) => new Promise((resolve, reject) => state.pending.push({ id, split, resolve, reject })),
  };
  return { state, dependencies,
    bulk: callable(app, "handleBulkRemoveTrainLeakage", dependencies),
    decide: callable(app, "handleSetDecision", dependencies),
    split: callable(app, "handleTestSplitChange", dependencies) };
}

test("superseded leakage requests cannot combine opposite removal plans", async () => {
  const value = leakage();
  const old = value.bulk();
  value.split("train");
  const latest = value.bulk();
  assert.equal(value.state.pending[0].split, "test");
  assert.equal(value.state.pending[1].split, "train");
  value.state.pending[1].resolve([2]); await latest;
  value.state.pending[0].resolve([1]); await old;
  assert.deepEqual(value.state.decisions, { 2: { action: "remove", label: "" } });
});

test("manual changes made while leakage is pending are preserved", async () => {
  const value = leakage(), pending = value.bulk();
  value.decide(1, "keep");
  value.decide(2, "relabel", "new");
  value.state.pending[0].resolve([1, 2, 3]); await pending;
  assert.deepEqual(value.state.decisions, {
    1: { action: "keep", label: "" }, 2: { action: "relabel", label: "new" },
    3: { action: "remove", label: "" },
  });
});

test("explicitly clearing a pending removal is a tracked decision", async () => {
  const value = leakage();
  value.decide(1, "remove");
  const pending = value.bulk();
  value.decide(1, "");
  value.state.pending[0].resolve([1]); await pending;
  assert.deepEqual(value.state.decisions, {});
  assert.ok(value.dependencies.decisionRevisions.current[1] > 0);
});

test("dataset switching invalidates pending leakage responses", async () => {
  const value = leakage(), pending = value.bulk();
  value.dependencies.datasetIdRef.current = "B";
  value.state.pending[0].resolve([1]); await pending;
  assert.deepEqual(value.state.decisions, {});
});

test("changing the selected split invalidates even an otherwise latest request", async () => {
  const value = leakage(), pending = value.bulk();
  value.split("holdout");
  value.state.pending[0].resolve([1]); await pending;
  assert.deepEqual(value.state.decisions, {});
});

test("a queued React updater rechecks generation before changing decisions", async () => {
  const value = leakage();
  const queued = [];
  value.dependencies.setDecisions = (update) => queued.push(update);
  const bulk = callable(app, "handleBulkRemoveTrainLeakage", value.dependencies);
  const pending = bulk();
  value.state.pending[0].resolve([1]); await pending;
  value.split("holdout");
  assert.deepEqual(queued[0]({}), {});
});

test("a superseded leakage error cannot replace a newer success message", async () => {
  const value = leakage(), old = value.bulk(), latest = value.bulk();
  value.state.pending[1].resolve([]); await latest;
  const messages = [...value.state.messages];
  value.state.pending[0].reject(new Error("stale error")); await old;
  assert.deepEqual(value.state.messages, messages);
});

function storage() {
  const entries = new Map();
  return { getItem: (key) => entries.get(key) ?? null,
    setItem: (key, value) => entries.set(key, value), removeItem: (key) => entries.delete(key) };
}

function historyEnvironment(browserStorage = storage()) {
  const state = { history: [], ready: false, pending: [] };
  const dependencies = {
    dataset: { id: "A", byRow: {} }, decisions: {}, historyGeneration: { current: 0 },
    pendingApply: { current: null }, crypto: { randomUUID: () => "request-" + Math.random() },
    localStorage: browserStorage,
    setAppliedReady: (value) => { state.ready = value; },
    setCurrentExportId: (value) => { state.exportId = value; },
    setExportHistory: (value) => { state.history = typeof value === "function" ? value(state.history) : value; },
    setApplying: (value) => { state.applying = value; }, setApplyMsg: (value) => { state.message = value; },
    getExportHistory: () => new Promise((resolve, reject) => state.pending.push({ resolve, reject })),
    applyDatasetDecisions: async (id, decisions, rows, options) => {
      options.onResult({ status: "applied", export_id: "new", applied_at: "now" }); return 0;
    },
  };
  return { state, dependencies,
    effect: () => callable(actions, "effect", dependencies)(),
    apply: () => callable(actions, "handleApply", dependencies)() };
}

test("late initial empty history cannot hide a successfully committed export", async () => {
  const value = historyEnvironment();
  const cleanup = value.effect();
  const pending = value.apply();
  await Promise.resolve(); await Promise.resolve();
  value.state.pending[1].resolve([{ export_id: "new", applied_at: "now" }]); await pending;
  value.state.pending[0].resolve([]); await Promise.resolve(); await Promise.resolve();
  assert.equal(value.state.ready, true);
  assert.equal(value.state.exportId, "new");
  assert.equal(value.state.history[0].export_id, "new");
  cleanup();
});

test("switching React datasets resets busy controls and ignores the old apply", async () => {
  const value = historyEnvironment();
  let resolveOld;
  value.dependencies.applyDatasetDecisions = () => new Promise((resolve) => { resolveOld = resolve; });
  const old = value.apply();
  assert.equal(value.state.applying, true);
  value.dependencies.dataset = { id: "B", byRow: {} };
  const cleanup = value.effect();
  assert.equal(value.state.applying, false);
  assert.equal(value.state.message, null);
  value.dependencies.applyDatasetDecisions = async (id, decisions, rows, options) => {
    options.onResult({ status: "applied", export_id: "B-export", applied_at: "now" }); return 0;
  };
  const latest = value.apply();
  resolveOld(0); await old;
  assert.equal(value.state.applying, true);
  await Promise.resolve(); await Promise.resolve();
  value.state.pending[1].resolve([{ export_id: "B-export", applied_at: "now" }]);
  await latest;
  value.state.pending[0].resolve([]); await Promise.resolve();
  assert.equal(value.state.exportId, "B-export");
  assert.equal(value.state.applying, false);
  cleanup();
});

test("history refresh failure preserves the committed export and reports success", async () => {
  const value = historyEnvironment();
  value.dependencies.getExportHistory = async () => { throw new Error("offline"); };
  await value.apply();
  assert.equal(value.state.ready, true);
  assert.equal(value.state.history[0].export_id, "new");
  assert.equal(value.state.exportId, "new");
  assert.match(value.state.message.text, /Export succeeded/);
  assert.notEqual(value.state.message.error, true);
});

test("ambiguous response retry keeps its key across component recreation", async () => {
  const browserStorage = storage(), first = historyEnvironment(browserStorage), keys = [];
  first.dependencies.applyDatasetDecisions = async (id, decisions, rows, options) => {
    keys.push(options.requestId); throw new Error("connection lost after commit");
  };
  await first.apply();
  const retry = historyEnvironment(browserStorage);
  retry.dependencies.getExportHistory = async () => [{ export_id: "same", applied_at: "now" }];
  retry.dependencies.applyDatasetDecisions = async (id, decisions, rows, options) => {
    keys.push(options.requestId);
    options.onResult({ status: "applied", export_id: "same", applied_at: "now", replayed: true,
                       warnings: ["Legacy receipt alias unavailable."] }); return 0;
  };
  await retry.apply();
  assert.equal(keys[0], keys[1]);
  assert.equal(retry.state.exportId, "same");
  assert.match(retry.state.message.text, /recovered/);
  assert.match(retry.state.message.text, /receipt alias/);
  assert.equal(browserStorage.getItem("mrclean-export-retry-A"), null);
});

// Shared mocked storage and independently extracted production handlers model
// two clients. These are not mounted React or real browser cross-tab tests.
test("React completion preserves another client's key and that client recovers it after reload", async () => {
  const browserStorage = storage();
  const tabA = historyEnvironment(browserStorage), tabB = historyEnvironment(browserStorage);
  const decisionsB = { 1: { action: "keep", label: "" } };
  tabB.dependencies.decisions = decisionsB;
  tabA.dependencies.crypto = { randomUUID: () => "key-A" };
  tabB.dependencies.crypto = { randomUUID: () => "key-B" };
  tabA.dependencies.getExportHistory = async () => [{ export_id: "export-A", applied_at: "now" }];
  let finishA, failB;
  tabA.dependencies.applyDatasetDecisions = (id, decisions, rows, options) => new Promise((resolve) => {
    assert.equal(options.requestId, "key-A");
    finishA = () => {
      options.onResult({ status: "applied", export_id: "export-A", applied_at: "now" });
      resolve(0);
    };
  });
  tabB.dependencies.applyDatasetDecisions = (id, decisions, rows, options) => new Promise((resolve, reject) => {
    assert.equal(options.requestId, "key-B"); failB = reject;
  });
  const pendingA = tabA.apply(), pendingB = tabB.apply();
  const keyB = browserStorage.getItem("mrclean-export-retry-A");
  assert.equal(JSON.parse(keyB).id, "key-B");
  finishA(); await pendingA;
  assert.equal(browserStorage.getItem("mrclean-export-retry-A"), keyB);
  assert.equal(tabA.state.exportId, "export-A");
  assert.equal(tabA.state.ready, true);
  failB(new Error("connection lost after commit")); await pendingB;
  assert.equal(browserStorage.getItem("mrclean-export-retry-A"), keyB);
  const reloadB = historyEnvironment(browserStorage);
  reloadB.dependencies.decisions = decisionsB;
  reloadB.dependencies.getExportHistory = async () => [{ export_id: "export-B", applied_at: "now" }];
  reloadB.dependencies.applyDatasetDecisions = async (id, decisions, rows, options) => {
    assert.equal(options.requestId, "key-B");
    options.onResult({ status: "applied", export_id: "export-B", applied_at: "now", replayed: true });
    return 1;
  };
  await reloadB.apply();
  assert.equal(reloadB.state.exportId, "export-B");
  assert.match(reloadB.state.message.text, /recovered/);
  assert.equal(browserStorage.getItem("mrclean-export-retry-A"), null);
});

test("React success removes the exact persisted key used by that request", async () => {
  const browserStorage = storage(), value = historyEnvironment(browserStorage);
  value.dependencies.crypto = { randomUUID: () => "completed-key" };
  value.dependencies.getExportHistory = async () => [];
  value.dependencies.applyDatasetDecisions = async (id, decisions, rows, options) => {
    assert.equal(options.requestId, "completed-key");
    assert.equal(JSON.parse(browserStorage.getItem("mrclean-export-retry-A")).id, "completed-key");
    options.onResult({ status: "applied", export_id: "completed", applied_at: "now" });
    return 0;
  };
  await value.apply();
  assert.equal(browserStorage.getItem("mrclean-export-retry-A"), null);
  assert.equal(value.state.exportId, "completed");
  assert.equal(value.state.applying, false);
});

test("React error or uncertain response cannot erase another client's persisted key", async () => {
  for (const message of ["request rejected", "Export outcome is uncertain; retry with the same key"]) {
    const value = historyEnvironment();
    let reject;
    value.dependencies.applyDatasetDecisions = () => new Promise((resolve, fail) => { reject = fail; });
    const pending = value.apply();
    const newer = JSON.stringify({ signature: "another client", id: "newer-key" });
    value.dependencies.localStorage.setItem("mrclean-export-retry-A", newer);
    reject(new Error(message)); await pending;
    assert.equal(value.dependencies.localStorage.getItem("mrclean-export-retry-A"), newer);
    assert.equal(value.state.message.error, true);
  }
});

test("React success survives unavailable or malformed optional browser storage", async () => {
  for (const mode of ["malformed", "read denied", "remove denied"]) {
    const browserStorage = storage(), value = historyEnvironment(browserStorage);
    value.dependencies.getExportHistory = async () => [];
    value.dependencies.applyDatasetDecisions = async (id, decisions, rows, options) => {
      if (mode === "malformed") browserStorage.setItem("mrclean-export-retry-A", "{");
      if (mode === "read denied") browserStorage.getItem = () => { throw new Error("storage blocked"); };
      if (mode === "remove denied") browserStorage.removeItem = () => { throw new Error("storage blocked"); };
      options.onResult({ status: "applied", export_id: "committed", applied_at: "now" });
      return 0;
    };
    await value.apply();
    assert.equal(value.state.exportId, "committed");
    assert.equal(value.state.ready, true);
    assert.notEqual(value.state.message.error, true);
    assert.equal(value.state.applying, false);
  }
});

test("a new confirmed export intent gets a new retry key", async () => {
  const value = historyEnvironment(), keys = [];
  value.dependencies.getExportHistory = async () => [];
  value.dependencies.applyDatasetDecisions = async (id, decisions, rows, options) => {
    keys.push(options.requestId); options.onResult({ status: "applied", export_id: "new" }); return 0;
  };
  await value.apply(); await value.apply();
  assert.notEqual(keys[0], keys[1]);
});

const html = fs.readFileSync(new URL("../../backend/app/static/index.html", import.meta.url), "utf8");
function staticEnvironment(browserStorage = storage()) {
  const controls = Object.fromEntries(["file", "text", "label", "split", "go", "open", "testname", "bulk", "links",
    "dash", "rev", "exp", "more", "toggle-overview", "q", "apply"].map(
    (name) => [name, { value: name === "testname" ? "test" : "", innerHTML: "", disabled: false, files: [],
      classList: { add() {} } }]));
  const pending = [];
  const context = { id: "A", decisions: {}, byRow: { 1: {}, 2: {} }, busy: false,
    $: (name) => controls[name], esc: String, say() {}, draw() {}, count() {},
    localStorage: browserStorage, FormData, URLSearchParams, document: { body: { classList: { remove() {} } } },
    api: () => new Promise((resolve) => pending.push(resolve)) };
  vm.createContext(context);
  vm.runInContext(html.slice(html.indexOf("let columns=[]"), html.indexOf("function parseCSV")), context);
  vm.runInContext(html.slice(html.indexOf("function clearResults()"), html.indexOf("let columns=[]")), context);
  vm.runInContext(html.slice(html.indexOf("function set(row"), html.indexOf("function count()")), context);
  vm.runInContext(html.slice(html.indexOf('$("bulk").onclick='), html.indexOf('$("apply").onclick=')), context);
  return { context, controls, pending };
}

test("static bulk responses preserve cleared decisions and changed split selection", async () => {
  const value = staticEnvironment();
  const pending = value.controls.bulk.onclick();
  value.context.set(1, "remove", ""); value.context.set(1, "", "");
  value.pending[0]({ json: async () => ({ rows: [1] }) }); await pending;
  assert.deepEqual(JSON.parse(JSON.stringify(value.context.decisions)), {});
  const next = value.controls.bulk.onclick();
  value.controls.testname.value = "train"; value.controls.testname.oninput();
  value.pending[1]({ json: async () => ({ rows: [1] }) }); await next;
  assert.deepEqual(JSON.parse(JSON.stringify(value.context.decisions)), {});
});

test("static history never combines one dataset with another's export IDs", async () => {
  const value = staticEnvironment();
  vm.runInContext(html.slice(html.indexOf("function exportLinks("), html.indexOf("function tools()")), value.context);
  const pending = value.context.showExportHistory(); value.context.id = "B";
  value.pending[0]({ json: async () => [{ export_id: "versionA", applied_at: "now" }] }); await pending;
  assert.equal(value.controls.links.innerHTML, "");
});

test("static newer history cannot be replaced by older empty history", async () => {
  const value = staticEnvironment();
  vm.runInContext(html.slice(html.indexOf("function exportLinks("), html.indexOf("function tools()")), value.context);
  const old = value.context.showExportHistory(), latest = value.context.showExportHistory();
  value.pending[1]({ json: async () => [{ export_id: "new", applied_at: "now" }] }); await latest;
  value.pending[0]({ json: async () => [] }); await old;
  assert.match(value.controls.links.innerHTML, /\/datasets\/A\/exports\/new\//);
});

test("a stale static apply cannot clear a newer dataset's retry key or enable its button", async () => {
  const value = staticEnvironment(), requests = [];
  value.controls.apply = { disabled: false };
  value.context.Blob = Blob;
  let nonce = 0;
  value.context.crypto = { randomUUID: () => "key-" + (++nonce) };
  value.context.api = (url, options) => new Promise((resolve, reject) => requests.push({ url, options, resolve, reject }));
  value.context.exportLinks = () => "links";
  value.context.showExportHistory = async () => {};
  vm.runInContext(html.slice(html.indexOf("const quote="), html.indexOf("const kind=")), value.context);
  vm.runInContext(html.slice(html.indexOf('$("apply").onclick='), html.indexOf("\n</script>")), value.context);
  value.context.byRow = { 1: { issue: "exact duplicate", rel: [], text: "alpha", label: "pos" } };
  value.context.decisions = { 1: { action: "remove", label: "" } };
  const old = value.controls.apply.onclick();
  value.context.id = "B";
  value.context.clearResults();
  value.context.byRow = { 1: { issue: "exact duplicate", rel: [], text: "beta", label: "neg" } };
  value.context.decisions = { 1: { action: "remove", label: "" } };
  const latest = value.controls.apply.onclick();
  requests[0].resolve({ json: async () => ({ export_id: "versionA" }) }); await old;
  assert.equal(value.controls.apply.disabled, true);
  requests[1].reject(new Error("lost reply after commit")); await latest;
  const retry = value.controls.apply.onclick();
  assert.equal(requests[2].options.headers["Idempotency-Key"], requests[1].options.headers["Idempotency-Key"]);
  requests[2].resolve({ json: async () => ({ export_id: "versionB", replayed: true }) }); await retry;
});

function staticApplyEnvironment(browserStorage = storage()) {
  const value = staticEnvironment(browserStorage), requests = [], messages = [];
  value.context.Blob = Blob;
  value.context.crypto = { randomUUID: () => "key-" + Math.random() };
  value.context.api = (url, options) => new Promise((resolve, reject) => requests.push({ url, options, resolve, reject }));
  value.context.say = (...args) => messages.push(args);
  vm.runInContext(html.slice(html.indexOf("const quote="), html.indexOf("const kind=")), value.context);
  vm.runInContext(html.slice(html.indexOf("function exportLinks("), html.indexOf("function tools()")), value.context);
  vm.runInContext(html.slice(html.indexOf('$("apply").onclick='), html.indexOf("\n</script>")), value.context);
  const ready = (label = "new") => {
    value.context.byRow = { 1: { issue: "exact duplicate", rel: [], text: "alpha", label: "pos" } };
    value.context.decisions = { 1: { action: "relabel", label } };
  };
  const returnToA = () => {
    value.context.id = "B"; value.context.clearResults();
    value.context.id = "A"; value.context.clearResults(); ready();
  };
  ready("old");
  return { ...value, requests, messages, ready, returnToA };
}

test("A to B to A keeps newer successful links, messages and persisted retry information", async () => {
  const value = staticApplyEnvironment();
  const old = value.controls.apply.onclick();
  value.returnToA();
  const latest = value.controls.apply.onclick();
  value.requests[1].resolve({ json: async () => ({ export_id: "new-success" }) });
  await new Promise((resolve) => setImmediate(resolve));
  value.requests[2].resolve({ json: async () => [{ export_id: "new-success", applied_at: "now" }] });
  await latest;
  assert.match(value.controls.links.innerHTML, /new-success/);
  // Another tab/request may have saved a newer retry record for this dataset.
  const saved = JSON.stringify({ signature: "newer intent", id: "newer-persisted-key" });
  value.context.localStorage.setItem("mrclean-export-retry-A", saved);
  const messages = [...value.messages], links = value.controls.links.innerHTML;
  value.requests[0].resolve({ json: async () => ({ export_id: "old-success" }) }); await old;
  assert.equal(value.controls.links.innerHTML, links);
  assert.deepEqual(value.messages, messages);
  assert.equal(value.context.localStorage.getItem("mrclean-export-retry-A"), saved);
  assert.equal(value.requests.length, 3); // Stale Apply did not initiate another history request.
});

test("A to B to A preserves an ambiguous newer request across reload and retry", async () => {
  const browserStorage = storage(), value = staticApplyEnvironment(browserStorage);
  const old = value.controls.apply.onclick();
  value.returnToA();
  const latest = value.controls.apply.onclick();
  const key = value.requests[1].options.headers["Idempotency-Key"];
  value.requests[0].resolve({ json: async () => ({ export_id: "old-success" }) }); await old;
  assert.equal(value.controls.apply.disabled, true);
  assert.equal(JSON.parse(browserStorage.getItem("mrclean-export-retry-A")).id, key);
  value.requests[1].reject(new Error("response lost after commit")); await latest;
  const reload = staticApplyEnvironment(browserStorage); reload.ready();
  const retry = reload.controls.apply.onclick();
  assert.equal(reload.requests[0].options.headers["Idempotency-Key"], key);
  reload.requests[0].resolve({ json: async () => ({ export_id: "recovered-new", replayed: true }) });
  await new Promise((resolve) => setImmediate(resolve));
  reload.requests[1].resolve({ json: async () => [{ export_id: "recovered-new", applied_at: "now" }] });
  await retry;
  assert.match(reload.controls.links.innerHTML, /recovered-new/);
  assert.equal(browserStorage.getItem("mrclean-export-retry-A"), null);
});

test("stale A errors and history-refresh errors cannot replace newer A results", async () => {
  const value = staticApplyEnvironment();
  const old = value.controls.apply.onclick();
  value.returnToA(); const latest = value.controls.apply.onclick();
  value.requests[1].resolve({ json: async () => ({ export_id: "new-success" }) });
  await new Promise((resolve) => setImmediate(resolve));
  value.requests[2].reject(new Error("history unavailable")); await latest;
  const messages = [...value.messages];
  value.requests[0].reject(new Error("old failure")); await old;
  assert.deepEqual(value.messages, messages);
  assert.match(value.controls.links.innerHTML, /new-success/);
});

test("current success removes only its exact persisted retry key", async () => {
  const value = staticApplyEnvironment(), pending = value.controls.apply.onclick();
  const newer = JSON.stringify({ signature: "another intent", id: "another-key" });
  value.context.localStorage.setItem("mrclean-export-retry-A", newer);
  value.requests[0].resolve({ json: async () => ({ export_id: "success" }) });
  await new Promise((resolve) => setImmediate(resolve));
  value.requests[1].reject(new Error("history unavailable")); await pending;
  assert.equal(value.context.localStorage.getItem("mrclean-export-retry-A"), newer);
});

test("the API client sends retry keys and exposes committed-export warnings", async () => {
  const source = fs.readFileSync(new URL("../src/services/api.ts", import.meta.url), "utf8");
  const api = await import("data:text/javascript;base64," + Buffer.from(compile(source)).toString("base64"));
  const original = globalThis.fetch;
  let result;
  globalThis.fetch = async (url, options) => {
    assert.equal(url, "/datasets/A/decisions");
    assert.equal(options.headers["Idempotency-Key"], "retry-key");
    return Response.json({ status: "applied", export_id: "version", warnings: ["receipt alias warning"] });
  };
  try {
    assert.equal(await api.applyDatasetDecisions("A", {}, {}, {
      requestId: "retry-key", onResult: (value) => { result = value; },
    }), 0);
    assert.equal(result.export_id, "version");
    assert.deepEqual(result.warnings, ["receipt alias warning"]);
  } finally {
    globalThis.fetch = original;
  }
});
