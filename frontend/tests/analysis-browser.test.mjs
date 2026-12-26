import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { test } from "node:test";
import { createServer } from "vite";

// An isolated headless profile prevents access to the user's browser storage.
// Set MRCLEAN_TEST_BROWSER to a Chromium executable on other platforms.
const browser = [process.env.MRCLEAN_TEST_BROWSER,
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe",
].find((candidate) => candidate && fs.existsSync(candidate));

async function runBrowser(t, page, expected, dataset) {
  const root = fileURLToPath(new URL("../", import.meta.url));
  let finish;
  const completed = new Promise((resolve) => { finish = resolve; });
  const visited = [];
  const capture = (req, res, next) => {
    visited.push(req.url);
    if (dataset && req.url === "/__test_dataset") { res.end(fs.readFileSync(dataset)); return; }
    if (req.method !== "POST" || !["/__analysis_results", "/__analysis_progress"].includes(req.url)) return next();
    let body = "";
    req.on("data", (chunk) => { body += chunk; });
    req.on("end", () => {
      res.end("ok");
      if (req.url === "/__analysis_results") finish(JSON.parse(body));
      else visited.push(body);
    });
  };
  const server = await createServer({ root, logLevel: "error", plugins: [{
    name: "analysis-test-results",
    configureServer(server) { server.middlewares.use(capture); },
  }], server: {
    host: "127.0.0.1", port: 18765, strictPort: false, hmr: false,
  } });
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "mrclean-analysis-browser-"));
  let child, deadline, stderr = "";
  try {
    await server.listen();
    const address = server.httpServer.address();
    child = spawn(browser, [
      "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
      "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--disable-backgrounding-occluded-windows",
      `--user-data-dir=${profile}`, "--disable-background-networking",
      `http://127.0.0.1:${address.port}/tests/${page}`,
    ], { windowsHide: true, stdio: ["ignore", "ignore", "pipe"] });
    child.stderr.on("data", (chunk) => { stderr += chunk; });
    const report = await Promise.race([completed, new Promise((_, reject) => {
      deadline = setTimeout(() => reject(new Error("Browser suite timed out; requests: " + visited.join(", ") + "; " + stderr)), dataset ? 120_000 : 60_000);
      child.once("error", reject);
    })]);
    if (page === "ai-insights.browser.html") {
      const evidence = path.resolve(root, "../output/gemini-verification");
      fs.mkdirSync(evidence, { recursive: true });
      fs.writeFileSync(path.join(evidence, "browser.json"), JSON.stringify(report, null, 2));
    }
    for (const result of report.results) t.diagnostic(`${result.passed ? "PASS" : "FAIL"} ${result.name}${result.error ? ": " + result.error : ""}`);
    if (dataset) {
      const evidence = path.resolve(root, "../output/ponytail-verification");
      fs.mkdirSync(evidence, { recursive: true });
      fs.writeFileSync(path.join(evidence, "live-browser.json"), JSON.stringify(report, null, 2));
      for (const measurement of report.measurements || []) t.diagnostic(JSON.stringify(measurement));
    }
    assert.equal(report.failed, 0, JSON.stringify(report.results.filter((r) => !r.passed)));
    assert.equal(report.passed, expected);
  } finally {
    clearTimeout(deadline);
    child?.kill();
    await server.close();
    t.diagnostic(`Isolated browser profile retained at ${profile}`);
  }
}

test("AI Insights mounted production components (mocked HTTP, real browser)", { skip: !browser }, async (t) => {
  await runBrowser(t, "ai-insights.browser.html", 12);
});

test("mounted React analysis lifecycle in Chromium (HTTP responses mocked)", {
  skip: browser ? false : "Set MRCLEAN_TEST_BROWSER to run the mounted browser tests",
  timeout: 90_000,
}, async (t) => { await runBrowser(t, "analysis-flow.browser.html", 9); });

test("real browser, Vite proxy, FastAPI, SQLite and exports with tamengl.csv", {
  skip: !browser || !process.env.MRCLEAN_LIVE_DATASET ? "Set MRCLEAN_LIVE_DATASET to run real HTTP integration" : false,
  timeout: 180_000,
}, async (t) => {
  const project = fileURLToPath(new URL("../../", import.meta.url));
  const testRoot = fs.mkdtempSync(path.join(os.tmpdir(), "mrclean-live-api-"));
  const python = process.env.MRCLEAN_TEST_PYTHON || "python";
  let target;
  const previousTarget = process.env.VITE_API_TARGET;
  const args = ["-B", "-m", "uvicorn", "live_app:app", "--app-dir", "backend/tests", "--host", "127.0.0.1", "--port", "0", "--no-use-colors"];
  const options = {
    cwd: project, windowsHide: true, stdio: ["ignore", "ignore", "pipe"],
    env: { ...process.env, MRCLEAN_TEST_ROOT: testRoot, PYTHONPATH: [path.join(project, "core"), path.join(project, "backend")].join(path.delimiter) },
  };
  let child;
  let errors = "";
  const start = async () => {
    child = spawn(python, args, options);
    child.stderr.on("data", (chunk) => { errors += chunk; });
    let ready = false;
    for (let i = 0; i < 100; i++) {
      if (child.exitCode !== null) throw new Error(errors);
      const running = errors.match(/Uvicorn running on (http:\/\/127\.0\.0\.1:\d+)/);
      if (running) {
        target = running[1];
        try { if ((await fetch(target + "/openapi.json")).ok) { ready = true; break; } } catch {}
      }
      await new Promise((r) => setTimeout(r, 100));
    }
    assert.ok(ready, "Isolated backend did not start: " + errors);
  };
  try {
    await start();
    process.env.VITE_API_TARGET = target;
    await runBrowser(t, "analysis-live.browser.html", 2, path.resolve(process.env.MRCLEAN_LIVE_DATASET));
    const evidence = path.join(project, "output/ponytail-verification/live-browser.json");
    const report = JSON.parse(fs.readFileSync(evidence, "utf8"));
    const snapshots = [...new Set(report.http.map((request) => request.path).filter((url) => /\/exports\/[a-f0-9]+\/(cleaned_dataset.csv|audit_log.json)$/.test(url)))];
    const ids = [...new Set(report.http.map((request) => request.path.match(/^\/datasets\/([a-f0-9]+)\/status$/)?.[1]).filter(Boolean))];
    assert.equal(snapshots.length, 12);
    const digest = async (url) => {
      const response = await fetch(target + url);
      assert.equal(response.status, 200);
      return createHash("sha256").update(Buffer.from(await response.arrayBuffer())).digest("hex");
    };
    const before = await Promise.all(snapshots.map(digest));
    const stopped = new Promise((resolve) => child.once("exit", resolve));
    child.kill(); await stopped;
    errors = "";
    await start();
    for (const id of ids) {
      assert.equal((await (await fetch(target + "/datasets/" + id + "/status")).json()).status, "done");
      assert.equal((await (await fetch(target + "/datasets/" + id + "/exports")).json()).length, 3);
    }
    assert.deepEqual(await Promise.all(snapshots.map(digest)), before);
    report.restartVerification = { passed: true, datasets: ids.length, immutableFiles: snapshots.length };
    fs.writeFileSync(evidence, JSON.stringify(report, null, 2));
    t.diagnostic("PASS API restart preserves completed results and all 12 historical CSV/audit files");
  } finally {
    child?.kill();
    if (previousTarget === undefined) delete process.env.VITE_API_TARGET;
    else process.env.VITE_API_TARGET = previousTarget;
    t.diagnostic(`Isolated database, exports and API logs retained at ${testRoot}`);
    fs.writeFileSync(path.join(testRoot, "api.log"), errors);
  }
});
