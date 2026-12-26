import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  ArrowRight,
  Database,
  FileUp,
  FolderOpen,
  Loader2,
  ShieldCheck,
} from "lucide-react";
import { IssueOverview } from "@/components/dashboard/IssueOverview";
import { IssueRecords } from "@/components/dashboard/IssueRecords";
import { ReviewActions } from "@/components/dashboard/ReviewActions";
import { WelcomePage } from "@/components/welcome/WelcomePage";
import {
  ApiError,
  getDatasetStatus,
  loadFullDataset,
  uploadDataset,
  inspectDatasetColumns,
  validateColumnSelection,
  getLeakageRemovals,
  type DecisionAction,
  type DecisionsMap,
  type IssueCategoryId,
  type LoadedDataset,
} from "@/services/api";

const ACTIVE_DATASET_KEY = "mrclean-active-dataset";
type DatasetSelection = { id: string; labelColumn?: string; splitColumn?: string };

function readActiveDataset(): DatasetSelection | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(ACTIVE_DATASET_KEY) || "null");
    if (!value || typeof value.id !== "string" || !value.id.trim()) return null;
    return {
      id: value.id,
      labelColumn: typeof value.labelColumn === "string" ? value.labelColumn : undefined,
      splitColumn: typeof value.splitColumn === "string" ? value.splitColumn : undefined,
    };
  } catch {
    return null;
  }
}

export function App() {
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [view, setView] = useState<"welcome" | "workspace">(() =>
    typeof window !== "undefined" && window.location.hash === "#workspace"
      ? "workspace"
      : "welcome"
  );

  useEffect(() => {
    const onHashChange = () => {
      setView(window.location.hash === "#workspace" ? "workspace" : "welcome");
    };
    window.addEventListener("hashchange", onHashChange);
    return () => window.removeEventListener("hashchange", onHashChange);
  }, []);

  const openWorkspace = () => {
    setView("workspace");
    if (window.location.hash !== "#workspace") {
      window.history.pushState(null, "", "#workspace");
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const openWelcome = () => {
    setView("welcome");
    if (window.location.hash === "#workspace") {
      window.history.pushState(null, "", window.location.pathname);
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const [file, setFile] = useState<File | null>(null);
  const [textCol, setTextCol] = useState("");
  const [labelCol, setLabelCol] = useState("");
  const [columns, setColumns] = useState<string[]>([]);
  const [inspectingColumns, setInspectingColumns] = useState(false);
  const columnRequest = useRef(0);
  const columnAbort = useRef<AbortController | null>(null);
  const uploadPending = useRef(false);
  const [splitCol, setSplitCol] = useState("");
  const [minhash, setMinhash] = useState(false);
  const [semantic, setSemantic] = useState(false);

  const [openId, setOpenId] = useState("");
  const [busy, setBusy] = useState(false);
  const [statusMessage, setStatusMessage] = useState<{
    text: string;
    error?: boolean;
    retryDataset?: boolean;
    retryColumns?: boolean;
  } | null>(null);

  const [dataset, setDataset] = useState<LoadedDataset | null>(null);
  const datasetIdRef = useRef<string | null>(null);
  const datasetRequest = useRef<AbortController | null>(null);
  const leakageGeneration = useRef(0);
  const decisionRevisions = useRef<Record<number, number>>({});
  const decisionRevision = useRef(0);
  const [activeCategory, setActiveCategory] = useState<IssueCategoryId | null>(
    null
  );
  const [decisions, setDecisions] = useState<DecisionsMap>({});
  const [testSplitName, setTestSplitName] = useState("test");
  const testSplitRef = useRef("test");
  const [bulkMessage, setBulkMessage] = useState("");

  const beginDatasetRequest = () => {
    uploadPending.current = false;
    columnAbort.current?.abort();
    columnRequest.current++;
    setInspectingColumns(false);
    datasetRequest.current?.abort();
    const request = new AbortController();
    datasetRequest.current = request;
    datasetIdRef.current = null;
    leakageGeneration.current++;
    setBusy(true);
    setDataset(null);
    setActiveCategory(null);
    return request;
  };

  const waitForNextPoll = (request: AbortController, delay: number) => new Promise<void>((resolve) => {
    if (request.signal.aborted) { resolve(); return; }
    const finish = () => {
      clearTimeout(timer);
      request.signal.removeEventListener("abort", finish);
      resolve();
    };
    const timer = setTimeout(finish, delay);
    request.signal.addEventListener("abort", finish, { once: true });
  });

  const readWithRetry = async <T,>(read: () => Promise<T>, request: AbortController): Promise<T> => {
    for (let attempt = 0; ; attempt++) {
      request.signal.throwIfAborted();
      try { return await read(); }
      catch (error) {
        if (datasetRequest.current !== request || request.signal.aborted ||
            !(error instanceof ApiError) || !error.retryable || attempt >= 2) throw error;
        setStatusMessage({ text: `Connection interrupted. Retrying (${attempt + 1}/2)... Dataset ID: ${datasetIdRef.current}` });
        await waitForNextPoll(request, 1500 * 2 ** attempt);
      }
    }
  };

  const pollUntilReady = async (
    datasetId: string,
    request: AbortController,
    opts?: { labelColumn?: string; splitColumn?: string }
  ) => {
    const current = () => datasetRequest.current === request && !request.signal.aborted;
    if (!current()) return;
    // Keep the identity as soon as the server accepts an upload, before any
    // status/results request can fail. Session storage is independent per tab.
    datasetIdRef.current = datasetId;
    setOpenId(datasetId);
    try {
      sessionStorage.setItem(ACTIVE_DATASET_KEY, JSON.stringify({ id: datasetId, ...opts }));
    } catch {
      // The visible Open field still retains the ID if browser storage is blocked.
    }
    const pollingStarted = Date.now();
    let completionSeconds: number | undefined;
    for (;;) {
      if (Date.now() - pollingStarted >= 15 * 60 * 1000) {
        throw new Error("Status monitoring paused after 15 minutes. The analysis may still be running; resume monitoring with Retry.");
      }
      const s = await readWithRetry(() => getDatasetStatus(datasetId, request.signal), request);
      if (!current()) return;
      if (s.status === "done") { completionSeconds = s.progress?.elapsed_seconds; break; }
      if (s.status === "failed") {
        throw new Error(`Analysis failed: ${s.error || "Unknown error"}`);
      }
      const stage = s.progress?.stage || "Analysing dataset...";
      const elapsed = s.progress ? ` ${Math.round(s.progress.elapsed_seconds)}s elapsed.` : "";
      setStatusMessage({ text: `${stage} (${s.status}).${elapsed} Dataset ID: ${datasetId}` });
      await waitForNextPoll(request, 1500);
      if (!current()) return;
    }

    setStatusMessage({ text: `Analysis finished. Loading results... Dataset ID: ${datasetId}` });
    const loaded = await readWithRetry(() => loadFullDataset(datasetId, opts, request.signal), request);
    if (!current()) return;
    let savedDecisions: DecisionsMap = {};
    try {
      const raw = localStorage.getItem(`mrclean-${datasetId}`);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) savedDecisions = parsed;
      }
    } catch {
      savedDecisions = {};
    }

    datasetIdRef.current = loaded.id;
    leakageGeneration.current++;
    decisionRevisions.current = {};
    setDataset(loaded);
    setDecisions(savedDecisions);
    setActiveCategory(null);
    setBulkMessage("");
    setStatusMessage({ text: `Analysis complete. Dataset ID: ${datasetId}${completionSeconds === undefined ? "" : ` (${completionSeconds.toFixed(1)}s)`}` });
  };

  const openDataset = async (selection: DatasetSelection) => {
    const request = beginDatasetRequest();
    setStatusMessage({ text: `Loading dataset ${selection.id}...` });
    try {
      await pollUntilReady(selection.id, request, selection);
    } catch (error) {
      if (datasetRequest.current !== request || request.signal.aborted) return;
      setStatusMessage({
        text: `${error instanceof Error ? error.message : "Could not open dataset."} Dataset ID: ${selection.id}. Use Open to retry.`,
        error: true,
        retryDataset: true,
      });
    } finally {
      if (datasetRequest.current === request && !request.signal.aborted) setBusy(false);
    }
  };

  useEffect(() => {
    const saved = readActiveDataset();
    const selected = fileInputRef.current?.files?.[0];
    if (datasetIdRef.current) {
      void openDataset(saved?.id === datasetIdRef.current ? saved : { id: datasetIdRef.current });
    } else if (selected && columnAbort.current) {
      // StrictMode can replay effects after an early file-selection event.
      setBusy(false);
      if (columnAbort.current.signal.aborted) void handleFileSelection(selected);
    } else {
      if (saved) void openDataset(saved);
      else { setBusy(false); setInspectingColumns(false); }
    }
    return () => {
      datasetRequest.current?.abort();
      columnAbort.current?.abort();
      uploadPending.current = false;
      datasetRequest.current = null;
      columnRequest.current++;
      leakageGeneration.current++;
    };
  }, []);

  const handleFileSelection = async (selected: File | null) => {
    const request = ++columnRequest.current;
    columnAbort.current?.abort();
    const controller = new AbortController();
    columnAbort.current = controller;
    setFile(selected);
    setColumns([]);
    setTextCol("");
    setLabelCol("");
    setSplitCol("");
    setInspectingColumns(Boolean(selected));
    if (!selected) { setStatusMessage(null); return; }
    setStatusMessage({ text: "Reading dataset columns..." });
    try {
      const found = await inspectDatasetColumns(selected, controller.signal);
      if (request !== columnRequest.current) return;
      setColumns(found);
      setStatusMessage({ text: "Columns loaded. Select text and label columns, then analyze." });
    } catch (error) {
      if (request !== columnRequest.current) return;
      setStatusMessage({
        text: error instanceof Error ? error.message : "Could not read dataset columns.",
        error: true,
        retryColumns: true,
      });
    } finally {
      if (request === columnRequest.current) setInspectingColumns(false);
    }
  };

  const handleAnalyze = async () => {
    if (busy || inspectingColumns || uploadPending.current) return;
    if (!file) {
      setStatusMessage({ text: "Choose a file first.", error: true });
      return;
    }
    try {
      validateColumnSelection(columns, textCol, labelCol, splitCol);
    } catch (error) {
      setStatusMessage({ text: (error as Error).message, error: true });
      return;
    }
    const request = beginDatasetRequest();
    uploadPending.current = true;
    setStatusMessage({ text: "Uploading dataset..." });
    try {
      const created = await uploadDataset({
        file,
        text: textCol,
        label: labelCol,
        split: splitCol,
        minhash,
        semantic,
      }, request.signal);
      if (datasetRequest.current !== request || request.signal.aborted) return;
      await pollUntilReady(created.id, request, {
        labelColumn: labelCol,
        splitColumn: splitCol,
      });
    } catch (error) {
      if (datasetRequest.current !== request || request.signal.aborted) return;
      setStatusMessage({
        text:
          `${error instanceof Error ? error.message : "Dataset analysis failed."}${datasetIdRef.current ? ` Dataset ID: ${datasetIdRef.current}. Use Open to retry.` : ""}`,
        error: true,
        retryDataset: Boolean(datasetIdRef.current),
      });
    } finally {
      if (datasetRequest.current === request && !request.signal.aborted) {
        uploadPending.current = false;
        setBusy(false);
      }
    }
  };

  const handleOpenExisting = async () => {
    const trimmed = openId.trim();
    if (busy || !trimmed) return;
    await openDataset({ id: trimmed });
  };

  const handleSetDecision = (
    row: number,
    action: DecisionAction,
    label = ""
  ) => {
    decisionRevisions.current[row] = ++decisionRevision.current;
    setDecisions((prev) => {
      const next = { ...prev };
      if (action) {
        next[row] = { action, label };
      } else {
        delete next[row];
      }
      if (dataset) {
        try {
          localStorage.setItem(
            `mrclean-${dataset.id}`,
            JSON.stringify(next)
          );
        } catch {
          // Ignore storage quota errors
        }
      }
      return next;
    });
  };

  const handleTestSplitChange = (value: string) => {
    testSplitRef.current = value;
    leakageGeneration.current++;
    setTestSplitName(value);
  };

  const handleBulkRemoveTrainLeakage = async () => {
    if (!dataset) return;
    const request = ++leakageGeneration.current;
    const datasetId = dataset.id;
    const selectedTest = testSplitRef.current;
    const revisions = { ...decisionRevisions.current };
    const isCurrent = () => request === leakageGeneration.current &&
      datasetIdRef.current === datasetId && testSplitRef.current === selectedTest;
    try {
      const rows = await getLeakageRemovals(datasetId, selectedTest);
      if (!isCurrent()) return;
      setDecisions((prev) => {
        if (!isCurrent()) return prev;
        const next = { ...prev };
        for (const row of rows) {
          if (dataset.byRow[row] && !next[row] &&
              decisionRevisions.current[row] === revisions[row]) {
            next[row] = { action: "remove", label: "" };
          }
        }
        try {
          localStorage.setItem("mrclean-" + dataset.id, JSON.stringify(next));
        } catch {
          // Ignore storage errors.
        }
        return next;
      });
      setBulkMessage(rows.length
        ? "Confirmed duplicate train/training rows marked for removal. Existing decisions preserved; review before applying."
        : "No recognized training rows overlap the selected test split. No rows were marked.");
    } catch (error) {
      if (!isCurrent()) return;
      setBulkMessage(error instanceof Error ? error.message : "Could not select leakage rows.");
    }
  };

  if (view === "welcome") {
    return <WelcomePage onOpenWorkspace={openWorkspace} />;
  }

  return (
    <div className="min-h-screen bg-background text-foreground relative isolate">
      <div
        aria-hidden="true"
        className="fg-beam-backdrop pointer-events-none fixed inset-0 -z-10"
      />

      {/* Sticky Top Header */}
      <header className="sticky top-0 z-40 border-b border-white/8 bg-background/80 backdrop-blur-md">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 sm:px-8 py-3.5">
          <div className="flex items-baseline gap-3">
            <button
              type="button"
              onClick={openWelcome}
              className="text-2xl font-extrabold tracking-tight text-foreground hover:opacity-90 cursor-pointer"
            >
              Mr.clean<span className="text-primary">.</span>
            </button>
            <span className="hidden sm:inline-block border-l border-white/15 pl-3 text-[11px] font-mono uppercase tracking-[0.18em] text-muted-foreground">
              Dataset Intelligence Dashboard
            </span>
          </div>

          <div className="flex items-center gap-3 text-xs text-muted-foreground">
            <button
              type="button"
              onClick={openWelcome}
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-card px-3 py-1.5 font-medium text-foreground hover:border-primary/60 cursor-pointer"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              <span>Welcome</span>
            </button>
            <span className="hidden md:inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1">
              <ShieldCheck className="h-3.5 w-3.5 text-primary" aria-hidden="true" />
              Tamil · Tanglish · English
            </span>
            {dataset && (
              <button
                type="button"
                onClick={() => {
                  setActiveCategory(null);
                  fileInputRef.current?.scrollIntoView({ behavior: "smooth" });
                }}
                className="rounded-lg border border-border bg-secondary px-3 py-1.5 font-medium text-foreground hover:border-primary/60 cursor-pointer"
              >
                Upload New
              </button>
            )}
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-7xl px-4 sm:px-8 py-8 space-y-8">
        {/* Intro Hero Strip (compact when dataset is loaded) */}
        {!dataset && (
          <section className="space-y-3 max-w-3xl">
            <p className="text-[11px] font-mono uppercase tracking-[0.2em] text-primary">
              Pre-Training Quality Assurance
            </p>
            <h1 className="text-3xl sm:text-5xl font-extrabold tracking-tight leading-[1.03]">
              Your Data. Cleaner.{" "}
              <span className="text-primary">Smarter. Reliable.</span>
            </h1>
            <p className="text-sm sm:text-base text-muted-foreground leading-relaxed">
              Upload a dataset to inspect issue counts by category, trace
              related duplicates and cross-split leakage, and export a verified
              training set with full auditability.
            </p>
          </section>
        )}

        {/* Upload & Open Dataset Workbench */}
        <section
          aria-label="Upload or open a dataset"
          className="rounded-2xl border border-border bg-card p-5 sm:p-6 space-y-5"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2.5">
              <div className="grid h-9 w-9 place-items-center rounded-xl bg-primary/15 text-primary border border-primary/25">
                <Database className="h-4 w-4" aria-hidden="true" />
              </div>
              <div>
                <h2 className="text-base font-semibold">
                  1. Upload or Open Dataset
                </h2>
                <p className="text-xs text-muted-foreground">
                  Supports CSV, TSV, JSON, JSONL, XLSX (max 20 MB)
                </p>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3.5">
            <label className="grid gap-1.5 text-xs text-muted-foreground">
              <span>Dataset file</span>
              <input
                ref={fileInputRef}
                type="file"
                disabled={busy}
                onChange={(e) => void handleFileSelection(e.target.files?.[0] ?? null)}
                className="rounded-xl border border-border bg-background px-3 py-2 text-xs text-foreground file:mr-2.5 file:rounded-lg file:border file:border-white/15 file:bg-secondary file:px-2.5 file:py-1 file:text-xs file:font-medium file:text-foreground cursor-pointer"
              />
            </label>

            <label className="grid gap-1.5 text-xs text-muted-foreground">
              <span>Text column</span>
              <select
                value={textCol}
                onChange={(e) => setTextCol(e.target.value)}
                disabled={busy || inspectingColumns || columns.length === 0}
                className="rounded-xl border border-border bg-background px-3 py-2 text-sm text-foreground focus:border-primary focus:outline-none"
              >
                <option value="">Select text column</option>
                {columns.map((column) => <option key={column} value={column}>{column}</option>)}
              </select>
            </label>

            <label className="grid gap-1.5 text-xs text-muted-foreground">
              <span>Label column</span>
              <select
                value={labelCol}
                onChange={(e) => setLabelCol(e.target.value)}
                disabled={busy || inspectingColumns || columns.length === 0}
                className="rounded-xl border border-border bg-background px-3 py-2 text-sm text-foreground focus:border-primary focus:outline-none"
              >
                <option value="">Select label column</option>
                {columns.map((column) => <option key={column} value={column}>{column}</option>)}
              </select>
            </label>

            <label className="grid gap-1.5 text-xs text-muted-foreground">
              <span>Split column (optional)</span>
              <select
                value={splitCol}
                onChange={(e) => setSplitCol(e.target.value)}
                disabled={busy || inspectingColumns || columns.length === 0}
                className="rounded-xl border border-border bg-background px-3 py-2 text-sm text-foreground focus:border-primary focus:outline-none"
              >
                <option value="">Not selected</option>
                {columns.map((column) => <option key={column} value={column}>{column}</option>)}
              </select>
            </label>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4 pt-1">
            <div className="flex flex-wrap items-center gap-3">
              <label className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-background/60 px-3 py-2 text-xs cursor-pointer">
                <input
                  type="checkbox"
                  checked={minhash}
                  title="Approximate candidate search; may miss near duplicates. Leave disabled for the complete bounded comparison path."
                  onChange={(e) => setMinhash(e.target.checked)}
                  className="accent-primary h-4 w-4"
                />
                <span>MinHash (large files)</span>
              </label>

              <label className="inline-flex items-center gap-2 rounded-xl border border-white/10 bg-background/60 px-3 py-2 text-xs cursor-pointer">
                <input
                  type="checkbox"
                  checked={semantic}
                  onChange={(e) => setSemantic(e.target.checked)}
                  className="accent-primary h-4 w-4"
                />
                <span>Semantic matching</span>
              </label>

              <button
                type="button"
                onClick={handleAnalyze}
                disabled={busy || inspectingColumns || !columns.includes(textCol) || !columns.includes(labelCol)}
                className="inline-flex items-center gap-2 rounded-xl bg-primary px-5 py-2.5 text-sm font-semibold text-primary-foreground hover:bg-[#f26a33] disabled:opacity-50 cursor-pointer"
              >
                {busy ? (
                  <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
                ) : (
                  <FileUp className="h-4 w-4" aria-hidden="true" />
                )}
                <span>{busy ? "Working..." : "Analyze Dataset"}</span>
                {!busy && <ArrowRight className="h-4 w-4" aria-hidden="true" />}
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <input
                type="text"
                value={openId}
                onChange={(e) => setOpenId(e.target.value)}
                placeholder="Open earlier dataset ID..."
                aria-label="Open earlier dataset by ID"
                className="w-56 sm:w-64 rounded-xl border border-border bg-background px-3 py-2 text-xs font-mono text-foreground placeholder:text-muted-foreground/60 focus:border-primary focus:outline-none"
              />
              <button
                type="button"
                onClick={handleOpenExisting}
                disabled={busy || !openId.trim()}
                className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-secondary px-3.5 py-2 text-xs font-medium text-foreground hover:border-primary/50 disabled:opacity-45 cursor-pointer"
              >
                <FolderOpen className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Open</span>
              </button>
            </div>
          </div>

          {statusMessage && (
            <div
              role="status"
              className={`rounded-xl border px-3.5 py-2.5 text-xs ${
                statusMessage.error
                  ? "border-red-400/35 bg-red-500/10 text-red-300"
                  : "border-white/10 bg-background/60 text-muted-foreground"
              }`}
            >
              {statusMessage.text}
              {statusMessage.error && statusMessage.retryColumns && file && !busy && (
                <button type="button" onClick={() => void handleFileSelection(file)}
                  className="ml-3 rounded-lg border border-border bg-secondary px-3 py-1 font-medium cursor-pointer">
                  Retry
                </button>
              )}
              {statusMessage.error && statusMessage.retryDataset && openId && !busy && (
                <button type="button" onClick={handleOpenExisting}
                  className="ml-3 rounded-lg border border-border bg-secondary px-3 py-1 font-medium cursor-pointer">
                  Retry
                </button>
              )}
            </div>
          )}
        </section>

        {/* Active Dataset Review Workspace */}
        {dataset && (
          <div className="space-y-8">
            {activeCategory === null ? (
              <IssueOverview
                dataset={dataset}
                selectedCategory={activeCategory}
                onSelectCategory={(cat) => setActiveCategory(cat)}
              />
            ) : (
              <IssueRecords
                dataset={dataset}
                category={activeCategory}
                decisions={decisions}
                testSplitName={testSplitName}
                onTestSplitChange={handleTestSplitChange}
                onSetDecision={handleSetDecision}
                onBulkRemoveTrainLeakage={handleBulkRemoveTrainLeakage}
                bulkMessage={bulkMessage}
                onBackToOverview={() => setActiveCategory(null)}
                onSwitchCategory={(cat) => setActiveCategory(cat)}
              />
            )}

            <ReviewActions
              dataset={dataset}
              decisions={decisions}
              testSplitName={testSplitName}
            />
          </div>
        )}
      </main>
    </div>
  );
}

export default App;
