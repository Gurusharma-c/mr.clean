import { useEffect, useRef, useState } from "react";
import {
  Activity,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  GitCompare,
  ShieldCheck,
} from "lucide-react";
import {
  applyDatasetDecisions,
  getExportHistory,
  getExportFileUrl,
  type ExportEntry,
  type ApplyResponse,
  compareDatasetVersions,
  downloadLeakFreeCsv,
  getDatasetFileUrl,
  runImpactCheck,
  type CompareResult,
  type DecisionsMap,
  type ImpactResult,
  type LoadedDataset,
} from "@/services/api";

interface ReviewActionsProps {
  dataset: LoadedDataset;
  decisions: DecisionsMap;
  testSplitName: string;
}

export function ReviewActions({
  dataset,
  decisions,
  testSplitName,
}: ReviewActionsProps) {
  const [applying, setApplying] = useState(false);
  const [appliedReady, setAppliedReady] = useState(false);
  const [exportHistory, setExportHistory] = useState<ExportEntry[]>([]);
  const [currentExportId, setCurrentExportId] = useState<string | null>(null);
  const historyGeneration = useRef(0);
  const pendingApply = useRef<{ signature: string; id: string } | null>(null);

  useEffect(() => {
    const request = ++historyGeneration.current;
    let active = true;
    setApplying(false);
    setApplyMsg(null);
    setAppliedReady(false);
    setExportHistory([]);
    setCurrentExportId(null);
    pendingApply.current = null;
    void getExportHistory(dataset.id).then((history) => {
      if (active && request === historyGeneration.current) {
        setExportHistory(history);
        setAppliedReady(history.length > 0);
        setCurrentExportId(history[history.length - 1]?.export_id ?? null);
      }
    }).catch(() => { /* Existing reports remain available if history cannot load. */ });
    return () => { active = false; historyGeneration.current++; };
  }, [dataset.id]);
  const [applyMsg, setApplyMsg] = useState<{ text: string; error?: boolean } | null>(null);


  const [leakFreeBusy, setLeakFreeBusy] = useState(false);
  const [leakFreeMsg, setLeakFreeMsg] = useState<{ text: string; error?: boolean } | null>(null);

  const [impactBusy, setImpactBusy] = useState(false);
  const [impactMsg, setImpactMsg] = useState<string | null>(null);
  const [impactData, setImpactData] = useState<ImpactResult | null>(null);

  const [compareId, setCompareId] = useState("");
  const [compareBusy, setCompareBusy] = useState(false);
  const [compareErr, setCompareErr] = useState<string | null>(null);
  const [compareData, setCompareData] = useState<CompareResult | null>(null);

  const decidedCount = Object.entries(decisions).filter(
    ([rowKey, dec]) => dec.action && dataset.byRow[Number(rowKey)]
  ).length;

  const handleApply = async () => {
    const request = ++historyGeneration.current;
    const signature = dataset.id + JSON.stringify(Object.entries(decisions).sort(
      ([a], [b]) => Number(a) - Number(b)));
    if (pendingApply.current?.signature !== signature) {
      let saved: { signature: string; id: string } | null = null;
      try { saved = JSON.parse(localStorage.getItem("mrclean-export-retry-" + dataset.id) || "null"); } catch { /* Optional browser storage. */ }
      pendingApply.current = saved?.signature === signature && typeof saved.id === "string" && saved.id.length > 0
        ? saved : { signature, id: crypto.randomUUID() };
    }
    const retryKey = pendingApply.current.id;
    try { localStorage.setItem("mrclean-export-retry-" + dataset.id, JSON.stringify(pendingApply.current)); } catch { /* The in-memory retry key still works. */ }
    setApplying(true);
    setApplyMsg(null);
    try {
      let committed: ApplyResponse | undefined;
      const count = await applyDatasetDecisions(
        dataset.id,
        decisions,
        dataset.byRow,
        { requestId: retryKey, onResult: (result) => { committed = result; } }
      );
      if (request !== historyGeneration.current) return;
      if (pendingApply.current?.id === retryKey) pendingApply.current = null;
      try {
        const storageKey = "mrclean-export-retry-" + dataset.id;
        const saved = JSON.parse(localStorage.getItem(storageKey) || "null");
        if (saved?.id === retryKey) localStorage.removeItem(storageKey);
      } catch { /* Optional browser storage; preserve the committed result. */ }
      setAppliedReady(true);
      setCurrentExportId(committed?.export_id ?? null);
      const published = committed;
      if (published?.export_id && published.applied_at) {
        setExportHistory((previous) => previous.some((entry) => entry.export_id === published.export_id)
          ? previous : [...previous, { export_id: published.export_id, applied_at: published.applied_at! }]);
      }
      const history = await getExportHistory(dataset.id).catch(() => null);
      if (request !== historyGeneration.current) return;
      if (history !== null) setExportHistory(history);
      setApplyMsg({
        text: (committed?.replayed ? "Previously committed export recovered." : `${count} decisions applied.`) +
          " Your original dataset remains unchanged." +
          (committed?.warnings?.length ? " " + committed.warnings.join(" ") : "") +
          (history === null ? " Export succeeded; history refresh is unavailable." : ""),
      });
    } catch (error) {
      if (request !== historyGeneration.current) return;
      setApplyMsg({
        text:
          error instanceof Error ? error.message : "Failed to apply decisions.",
        error: true,
      });
    } finally {
      if (request === historyGeneration.current) setApplying(false);
    }
  };

  const handleLeakFree = async () => {
    setLeakFreeBusy(true);
    setLeakFreeMsg({ text: "Preparing leak-free dataset..." });
    try {
      const blob = await downloadLeakFreeCsv(dataset.id, testSplitName);
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "leak_free_dataset.csv";
      anchor.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setLeakFreeMsg({ text: "Leak-free dataset download started." });
    } catch (error) {
      setLeakFreeMsg({
        text:
          error instanceof Error
            ? error.message
            : "Could not download leak-free dataset.",
        error: true,
      });
    } finally {
      setLeakFreeBusy(false);
    }
  };

  const handleImpact = async () => {
    setImpactBusy(true);
    setImpactMsg(null);
    try {
      const result = await runImpactCheck(dataset.id, testSplitName);
      setImpactData(result);
    } catch (error) {
      setImpactData(null);
      setImpactMsg(
        error instanceof Error ? error.message : "Impact check failed."
      );
    } finally {
      setImpactBusy(false);
    }
  };

  const handleCompare = async () => {
    if (!compareId.trim()) return;
    setCompareBusy(true);
    setCompareErr(null);
    try {
      const result = await compareDatasetVersions(compareId, dataset.id);
      setCompareData(result);
    } catch (error) {
      setCompareData(null);
      setCompareErr(
        error instanceof Error ? error.message : "Version comparison failed."
      );
    } finally {
      setCompareBusy(false);
    }
  };

  const exportFiles: Array<{
    name:
      | "cleaned_dataset.csv"
      | "audit_log.json"
      | "issues_report.csv"
      | "quality_report.pdf";
    label: string;
  }> = [
    { name: "cleaned_dataset.csv", label: "cleaned_dataset.csv" },
    { name: "audit_log.json", label: "audit_log.json" },
    { name: "issues_report.csv", label: "issues_report.csv" },
    { name: "quality_report.pdf", label: "quality_report.pdf" },
  ];

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
      {/* Apply Decisions & Exports */}
      <section
        aria-label="Apply decisions and download exports"
        className="rounded-2xl border border-border bg-card p-5 sm:p-6 space-y-4"
      >
        <div>
          <p className="text-[11px] font-mono uppercase tracking-[0.18em] text-primary">
            Human-in-the-Loop Export
          </p>
          <h2 className="text-lg font-semibold mt-0.5">
            Apply Decisions &amp; Download
          </h2>
          <p className="text-xs text-muted-foreground mt-1">
            Generate your cleaned dataset, JSON audit log, issues CSV and PDF
            quality report without altering the original file.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={handleApply}
            disabled={applying}
            className="inline-flex items-center gap-2 rounded-xl bg-primary px-4 py-2.5 text-sm font-semibold text-primary-foreground hover:bg-[#f26a33] disabled:opacity-50 cursor-pointer"
          >
            <CheckCircle2 className="h-4 w-4" aria-hidden="true" />
            <span>{applying ? "Applying..." : "Apply my decisions"}</span>
          </button>
          <span className="text-xs font-mono text-muted-foreground">
            {decidedCount} {decidedCount === 1 ? "row" : "rows"} decided
          </span>
        </div>

        {applyMsg && (
          <div
            role="status"
            className={`rounded-xl border px-3.5 py-2.5 text-xs ${
              applyMsg.error
                ? "border-red-400/35 bg-red-500/10 text-red-300"
                : "border-emerald-400/35 bg-emerald-500/10 text-emerald-200"
            }`}
          >
            {applyMsg.text}
          </div>
        )}

        <div className="pt-2 border-t border-white/8 space-y-2">
          <div className="text-xs font-mono uppercase tracking-wider text-muted-foreground">
            Available Downloads
          </div>
          <div className="flex flex-wrap gap-2">
            <a
              href={getDatasetFileUrl(dataset.id, "original_dataset.csv")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background/70 px-3 py-1.5 text-xs font-medium text-foreground hover:border-primary/50"
            >
              <Download className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
              <span>original_dataset.csv</span>
            </a>
            <a
              href={getDatasetFileUrl(dataset.id, "issues_report.csv")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-cyan/30 bg-cyan/10 px-3 py-1.5 text-xs font-medium text-cyan hover:bg-cyan/20"
            >
              <FileSpreadsheet className="h-3.5 w-3.5" aria-hidden="true" />
              <span>issues_report.csv</span>
            </a>
            <a
              href={getDatasetFileUrl(dataset.id, "quality_report.pdf")}
              className="inline-flex items-center gap-1.5 rounded-lg border border-cyan/30 bg-cyan/10 px-3 py-1.5 text-xs font-medium text-cyan hover:bg-cyan/20"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              <span>quality_report.pdf</span>
            </a>
            {appliedReady && exportFiles
                .filter(
                  (f) =>
                    f.name === "cleaned_dataset.csv" ||
                    f.name === "audit_log.json"
                )
                .map((file) => (
                  <a
                    key={file.name}
                    href={currentExportId
                      ? getExportFileUrl(dataset.id, currentExportId, file.name as "cleaned_dataset.csv" | "audit_log.json")
                      : getDatasetFileUrl(dataset.id, file.name)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-primary/40 bg-primary/15 px-3 py-1.5 text-xs font-medium text-primary hover:bg-primary/25"
                  >
                    <Download className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>{file.label}</span>
                  </a>
                ))}
          </div>
          {exportHistory.length > 0 && (
            <details className="text-xs text-muted-foreground">
              <summary className="cursor-pointer">Export history ({exportHistory.length})</summary>
              <ul className="mt-2 space-y-2">
                {exportHistory.filter((entry) => entry.export_id).map((entry) => (
                  <li key={entry.export_id} className="flex flex-wrap gap-3">
                    <span>{entry.applied_at}</span>
                    <a className="text-primary" href={getExportFileUrl(dataset.id, entry.export_id!, "cleaned_dataset.csv")}>CSV</a>
                    <a className="text-primary" href={getExportFileUrl(dataset.id, entry.export_id!, "audit_log.json")}>Audit JSON</a>
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      </section>

      {/* More Tools: Leak-Free Export, Impact Check & Version Comparison */}
      <section
        aria-label="Additional dataset tools"
        className="rounded-2xl border border-border bg-card p-5 sm:p-6 space-y-4"
      >
        <div>
          <p className="text-[11px] font-mono uppercase tracking-[0.18em] text-cyan">
            Evaluation &amp; Versioning
          </p>
          <h2 className="text-lg font-semibold mt-0.5">
            Leak-Free Export, Impact &amp; Diff
          </h2>
          <p className="text-xs text-muted-foreground mt-1">
            Uses test split{" "}
            <span className="font-mono text-foreground">{testSplitName || "test"}</span>{" "}
            for leak-free export and before/after model scoring. Leak-free export removes only
            train/training exact duplicates overlapping that split; validation, development,
            unknown and missing splits are preserved. Split names ignore case and surrounding whitespace.
          </p>
        </div>

        <div className="flex flex-wrap gap-2.5">
          <button
            type="button"
            onClick={handleLeakFree}
            disabled={leakFreeBusy || !dataset.splitEvaluated}
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-secondary px-3.5 py-2 text-xs font-medium text-foreground hover:border-primary/50 disabled:opacity-45 cursor-pointer"
          >
            <ShieldCheck className="h-4 w-4 text-cyan" aria-hidden="true" />
            <span>
              {leakFreeBusy ? "Preparing..." : "Download leak-free dataset"}
            </span>
          </button>

          <button
            type="button"
            onClick={handleImpact}
            disabled={impactBusy || !dataset.splitEvaluated}
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-secondary px-3.5 py-2 text-xs font-medium text-foreground hover:border-primary/50 disabled:opacity-45 cursor-pointer"
          >
            <Activity className="h-4 w-4 text-primary" aria-hidden="true" />
            <span>
              {impactBusy ? "Training models..." : "Run impact check"}
            </span>
          </button>
        </div>

        {leakFreeMsg && (
          <p
            role="status"
            className={`text-xs ${
              leakFreeMsg.error ? "text-red-300" : "text-muted-foreground"
            }`}
          >
            {leakFreeMsg.text}
          </p>
        )}

        {impactMsg && <p className="text-xs text-red-300">{impactMsg}</p>}

        {impactData && (
          <div className="grid grid-cols-2 gap-3 rounded-xl border border-white/10 bg-background/70 p-3.5 text-xs">
            <div>
              <div className="font-mono text-[10px] uppercase text-muted-foreground">
                Original Train
              </div>
              <div className="text-sm font-semibold mt-1">
                Accuracy {impactData.original.accuracy} · F1{" "}
                {impactData.original.macro_f1}
              </div>
              <div className="text-muted-foreground mt-0.5">
                {impactData.original.train_rows} train rows
              </div>
            </div>
            <div>
              <div className="font-mono text-[10px] uppercase text-primary">
                Cleaned Train
              </div>
              <div className="text-sm font-semibold mt-1">
                Accuracy {impactData.cleaned.accuracy} · F1{" "}
                {impactData.cleaned.macro_f1}
              </div>
              <div className="text-muted-foreground mt-0.5">
                {impactData.cleaned.train_rows} train rows
              </div>
            </div>
          </div>
        )}

        <div className="pt-3 border-t border-white/8 space-y-2.5">
          <div className="flex flex-wrap items-end gap-2">
            <label className="grid gap-1 text-xs text-muted-foreground flex-1 min-w-[200px]">
              <span>Compare with an older dataset ID</span>
              <input
                type="text"
                value={compareId}
                onChange={(e) => setCompareId(e.target.value)}
                placeholder="Paste previous 32-char dataset id"
                className="rounded-lg border border-border bg-background px-3 py-1.5 text-xs font-mono text-foreground focus:border-primary focus:outline-none"
              />
            </label>
            <button
              type="button"
              onClick={handleCompare}
              disabled={compareBusy || !compareId.trim()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-secondary px-3.5 py-2 text-xs font-medium text-foreground hover:border-primary/50 disabled:opacity-45 cursor-pointer"
            >
              <GitCompare className="h-3.5 w-3.5" aria-hidden="true" />
              <span>{compareBusy ? "Comparing..." : "Compare"}</span>
            </button>
          </div>
          {compareErr && <p className="text-xs text-red-300">{compareErr}</p>}
          {compareData && (
            <div className="rounded-xl border border-white/10 bg-background/70 px-3.5 py-2.5 text-xs font-mono text-foreground">
              Added {compareData.added.count} · Removed{" "}
              {compareData.removed.count} · Relabelled{" "}
              {compareData.relabelled.count}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
