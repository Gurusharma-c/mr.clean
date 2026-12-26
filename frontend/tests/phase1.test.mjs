import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import { createRequire } from "node:module";
import { test, afterEach } from "node:test";

const require = createRequire(new URL("../package.json", import.meta.url));
const ts = require("typescript");
const source = fs.readFileSync(new URL("../src/services/api.ts", import.meta.url), "utf8");
const compile = (text) => ts.transpileModule(text, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const api = await import("data:text/javascript;base64," + Buffer.from(compile(source)).toString("base64"));
const originalFetch = globalThis.fetch;
afterEach(() => { globalThis.fetch = originalFetch; });

function appHandler(name, dependencies) {
  dependencies = {
    leakageGeneration: { current: 0 }, decisionRevisions: { current: {} },
    columnAbort: { current: null }, uploadPending: { current: false },
    testSplitRef: { current: dependencies.testSplitName || "test" },
    ...dependencies,
  };
  const text = fs.readFileSync(new URL("../src/App.tsx", import.meta.url), "utf8");
  const tree = ts.createSourceFile("App.tsx", text, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX);
  let initializer;
  function visit(node) {
    if (ts.isVariableDeclaration(node) && node.name.getText(tree) === name) initializer = node.initializer;
    ts.forEachChild(node, visit);
  }
  visit(tree);
  assert.ok(initializer, name + " exists");
  return new Function(...Object.keys(dependencies),
    compile("const handler = " + initializer.getText(tree)) + "\nreturn handler;")(...Object.values(dependencies));
}

test("inspection uploads the file and returns actual arbitrary headers", async () => {
  globalThis.fetch = async (path, init) => {
    assert.equal(path, "/datasets/columns");
    assert.equal(init.method, "POST");
    assert.equal(init.body.get("file").name, "lyrics.csv");
    return Response.json({ columns: ["Tanglishlyrics", "Mood", "Movie"] });
  };
  const file = new File(["Tanglishlyrics,Mood\nhello,pos"], "lyrics.csv");
  assert.deepEqual(await api.inspectDatasetColumns(file), ["Tanglishlyrics", "Mood", "Movie"]);
});

test("column selection validates actual names and required choices", () => {
  for (const columns of [["Tanglishlyrics", "Mood"], ["Text", "Label"], ["custom body", "target state"]]) {
    api.validateColumnSelection(columns, columns[0], columns[1], "");
    assert.throws(() => api.validateColumnSelection(columns, "", columns[1], ""), /Select a text/);
    assert.throws(() => api.validateColumnSelection(columns, columns[0], " ", ""), /Select a label/);
    assert.throws(() => api.validateColumnSelection(columns, "missing", columns[1], ""), /not in this dataset/);
    assert.throws(() => api.validateColumnSelection(columns, columns[0], columns[1], "absent"), /split/);
  }
});

test("unusable inspection results and server errors remain clear", async () => {
  const file = new File([""], "empty.csv");
  globalThis.fetch = async () => Response.json({ columns: [] });
  await assert.rejects(api.inspectDatasetColumns(file), /no valid column headers/);
  globalThis.fetch = async () => Response.json({ detail: "Invalid dataset headers." }, { status: 400 });
  await assert.rejects(api.inspectDatasetColumns(file), /Invalid dataset headers/);
});

test("React analysis handler prevents upload with a blank or stale selection", async () => {
  let uploaded = false, status;
  const handler = appHandler("handleAnalyze", {
    busy: false, inspectingColumns: false, file: new File(["x"], "x.csv"),
    columns: ["Movie", "Mood"], textCol: "", labelCol: "Mood", splitCol: "",
    validateColumnSelection: api.validateColumnSelection,
    setStatusMessage: (value) => { status = value; },
    uploadDataset: () => { uploaded = true; },
  });
  await handler();
  assert.equal(uploaded, false);
  assert.equal(status.error, true);
  assert.match(status.text, /Select a text column/);
});

test("React file selection resets old choices and loads uploaded headers", async () => {
  const values = {};
  const handler = appHandler("handleFileSelection", {
    columnRequest: { current: 0 },
    setFile: (x) => { values.file = x; },
    setColumns: (x) => { values.columns = x; },
    setTextCol: (x) => { values.text = x; },
    setLabelCol: (x) => { values.label = x; },
    setSplitCol: (x) => { values.split = x; },
    setInspectingColumns: (x) => { values.loading = x; },
    setStatusMessage: (x) => { values.status = x; },
    inspectDatasetColumns: async () => ["Text", "Label"],
  });
  await handler(new File(["Text,Label"], "input.csv"));
  assert.deepEqual(values.columns, ["Text", "Label"]);
  assert.equal(values.text, "");
  assert.equal(values.label, "");
  assert.equal(values.split, "");
  assert.equal(values.loading, false);
});

test("older column responses cannot replace a newer selected file", async () => {
  const values = {}, pending = [];
  const handler = appHandler("handleFileSelection", {
    columnRequest: { current: 0 },
    setFile: (x) => { values.file = x; },
    setColumns: (x) => { values.columns = x; },
    setTextCol: () => {}, setLabelCol: () => {}, setSplitCol: () => {},
    setInspectingColumns: (x) => { values.loading = x; },
    setStatusMessage: () => {},
    inspectDatasetColumns: () => new Promise((resolve) => pending.push(resolve)),
  });
  const first = handler(new File(["old"], "old.csv"));
  const second = handler(new File(["new"], "new.csv"));
  pending[1](["new body", "new target"]);
  await second;
  pending[0](["old body", "old target"]);
  await first;
  assert.deepEqual(values.columns, ["new body", "new target"]);
  assert.equal(values.file.name, "new.csv");
});

test("bulk removal uses backend-selected rows and preserves existing decisions", async () => {
  let decisions = { 2: { action: "keep", label: "" } }, message;
  const handler = appHandler("handleBulkRemoveTrainLeakage", {
    dataset: { id: "dataset", byRow: { 1: {}, 2: {}, 3: {}, 4: {} } },
    datasetIdRef: { current: "dataset" },
    testSplitName: "holdout",
    getLeakageRemovals: async (id, testName) => {
      assert.equal(testName, "holdout");
      return [1, 2];
    },
    setDecisions: (update) => { decisions = update(decisions); },
    localStorage: { setItem: () => {} },
    setBulkMessage: (value) => { message = value; },
  });
  await handler();
  assert.deepEqual(decisions, { 1: { action: "remove", label: "" }, 2: { action: "keep", label: "" } });
  assert.match(message, /Existing decisions preserved/);
});

test("late leakage results cannot change another dataset's decisions", async () => {
  const reference = { current: "first" };
  let resolve, updated = false;
  const handler = appHandler("handleBulkRemoveTrainLeakage", {
    dataset: { id: "first", byRow: { 1: {} } }, datasetIdRef: reference,
    testSplitName: "test",
    getLeakageRemovals: () => new Promise((done) => { resolve = done; }),
    setDecisions: () => { updated = true; },
    setBulkMessage: () => {}, localStorage: { setItem: () => {} },
  });
  const pending = handler();
  reference.current = "second";
  resolve([1]);
  await pending;
  assert.equal(updated, false);
});

test("leakage API encodes the chosen split", async () => {
  globalThis.fetch = async (path) => {
    assert.equal(path, "/datasets/id/leakage-removals?test=Hold+Out");
    return Response.json({ rows: [1, 4] });
  };
  assert.deepEqual(await api.getLeakageRemovals("id", "Hold Out"), [1, 4]);
});

test("empty decisions can generate an unchanged export", async () => {
  globalThis.fetch = async (path, init) => {
    assert.equal(path, "/datasets/id/decisions");
    assert.equal(await init.body.get("file").text(), "row,issue,related_rows,text,label,action,new_label\r\n");
    return Response.json({ status: "applied" });
  };
  assert.equal(await api.applyDatasetDecisions("id", {}, {}), 0);
});

test("history and immutable export URLs remain accessible", async () => {
  globalThis.fetch = async (path) => {
    assert.equal(path, "/datasets/id/exports");
    return Response.json([{ export_id: "version", applied_at: "now", decisions: [] }]);
  };
  assert.equal((await api.getExportHistory("id"))[0].export_id, "version");
  assert.equal(api.getExportFileUrl("id", "version", "audit_log.json"), "/datasets/id/exports/version/audit_log.json");
});

test("static frontend loads dynamic selectors and blocks analysis before selection", async () => {
  const text = fs.readFileSync(new URL("../../backend/app/static/index.html", import.meta.url), "utf8");
  const block = text.slice(text.indexOf("let columns=[]"), text.indexOf("function parseCSV"));
  const controls = Object.fromEntries(["file", "text", "label", "split", "go", "open", "testname"].map(
    name => [name, { value: "", innerHTML: "", disabled: false, files: [] }]));
  const context = {
    $: name => controls[name], busy: false, FormData,
    esc: value => String(value), say: () => {},
    api: async () => Response.json({ columns: ["Tanglishlyrics", "Mood"] }),
  };
  vm.runInNewContext(block, context);
  controls.file.files = [new File(["x"], "input.csv")];
  await controls.file.onchange();
  assert.match(controls.text.innerHTML, /Tanglishlyrics/);
  assert.match(controls.label.innerHTML, /Mood/);
  assert.equal(controls.go.disabled, true);
  controls.text.value = "Tanglishlyrics"; controls.label.value = "Mood";
  controls.text.onchange();
  assert.equal(controls.go.disabled, false);
});

test("the complete static frontend script remains valid JavaScript", () => {
  const html = fs.readFileSync(new URL("../../backend/app/static/index.html", import.meta.url), "utf8");
  const scripts = [...html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/g)];
  assert.ok(scripts.length > 0);
  for (const [, script] of scripts) assert.doesNotThrow(() => new vm.Script(script));
});
