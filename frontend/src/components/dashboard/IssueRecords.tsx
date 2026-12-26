import { useMemo, useState } from "react";
import {
  ArrowLeft,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Search,
  Trash2,
} from "lucide-react";
import {
  type DecisionAction,
  type DecisionsMap,
  type IssueCategoryId,
  type IssueCluster,
  type LoadedDataset,
  type ParsedIssueLine,
} from "@/services/api";
import { cn } from "@/lib/utils";
import { AIInsights } from "./AIInsights";

interface IssueRecordsProps {
  dataset: LoadedDataset;
  category: IssueCategoryId;
  decisions: DecisionsMap;
  testSplitName: string;
  onTestSplitChange: (value: string) => void;
  onSetDecision: (row: number, action: DecisionAction, label?: string) => void;
  onBulkRemoveTrainLeakage: () => void;
  bulkMessage: string;
  onBackToOverview: () => void;
  onSwitchCategory: (category: IssueCategoryId) => void;
}

const CATEGORY_META: Record<
  IssueCategoryId,
  { title: string; subtitle: string }
> = {
  review: {
    title: "Needs Review",
    subtitle:
      "All unique flagged rows requiring human inspection before clean dataset export.",
  },
  leak: {
    title: "Leakage",
    subtitle:
      "Records appearing across both training and test splits. Remove train-side duplicates to protect evaluation.",
  },
  dup: {
    title: "Duplicates",
    subtitle: "Exact duplicate groups collapsed with expandable related rows.",
  },
  conf: {
    title: "Label Conflicts",
    subtitle:
      "Records with matching or near-matching text that carry conflicting labels.",
  },
  sim: {
    title: "Similar Records",
    subtitle:
      "Near-duplicate, Tamil/Tanglish transliteration, negation/number warning, and semantic candidates.",
  },
  miss: {
    title: "Missing Values",
    subtitle: "Rows containing empty or missing cells in inspected columns.",
  },
  fmt: {
    title: "Formatting Issues",
    subtitle:
      "Leading/trailing whitespace, repeated spaces, or non-NFC Unicode rows.",
  },
};

const PAGE_SIZE = 25;

function kindBadgeClass(kind: ParsedIssueLine["kind"]): string {
  switch (kind) {
    case "leak":
      return "bg-red-500/15 text-red-300 border-red-400/30";
    case "dup":
      return "bg-amber-500/15 text-amber-300 border-amber-400/30";
    case "conf":
      return "bg-purple-500/15 text-purple-300 border-purple-400/30";
    case "sim":
      return "bg-sky-500/15 text-sky-300 border-sky-400/30";
    case "miss":
      return "bg-orange-500/15 text-orange-300 border-orange-400/30";
    default:
      return "bg-secondary text-muted-foreground border-border";
  }
}

export function IssueRecords({
  dataset,
  category,
  decisions,
  testSplitName,
  onTestSplitChange,
  onSetDecision,
  onBulkRemoveTrainLeakage,
  bulkMessage,
  onBackToOverview,
  onSwitchCategory,
}: IssueRecordsProps) {
  const [searchQuery, setSearchQuery] = useState("");
  const [page, setPage] = useState(0);
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>(
    {}
  );

  const clusters = dataset.clustersByCategory[category] ?? [];
  const rowCount = dataset.counts[category] ?? 0;
  const meta = CATEGORY_META[category];

  const filteredClusters = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return clusters;
    return clusters.filter((cluster) => {
      const all = [cluster.primary, ...cluster.related];
      return all.some(
        (item) =>
          item.text.toLowerCase().includes(q) ||
          item.issue.toLowerCase().includes(q) ||
          String(item.row).includes(q) ||
          item.label.toLowerCase().includes(q)
      );
    });
  }, [clusters, searchQuery]);

  const totalPages = Math.max(1, Math.ceil(filteredClusters.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages - 1);
  const pageItems = filteredClusters.slice(
    safePage * PAGE_SIZE,
    (safePage + 1) * PAGE_SIZE
  );

  const decidedCount = Object.values(decisions).filter((d) => d.action).length;

  const toggleExpanded = (clusterId: string) => {
    setExpandedGroups((prev) => ({ ...prev, [clusterId]: !prev[clusterId] }));
  };

  const renderDecisionControls = (item: ParsedIssueLine) => {
    const dec = decisions[item.row] ?? { action: "", label: "" };
    const options: Array<{ value: DecisionAction; label: string }> = [
      { value: "keep", label: "Keep" },
      { value: "remove", label: "Remove" },
      { value: "", label: "Undecided" },
      { value: "relabel", label: "Relabel" },
    ];

    return (
      <div className="flex flex-wrap items-center gap-1.5">
        <div
          className="inline-flex rounded-lg border border-border bg-background/80 p-0.5"
          role="group"
          aria-label={`Decision for row ${item.row}`}
        >
          {options.map((opt) => {
            const active = dec.action === opt.value;
            return (
              <button
                key={opt.label}
                type="button"
                aria-pressed={active}
                onClick={() =>
                  onSetDecision(
                    item.row,
                    opt.value,
                    opt.value === "relabel" ? dec.label : ""
                  )
                }
                className={cn(
                  "rounded-md px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer",
                  active && opt.value === "keep" && "bg-emerald-500/25 text-emerald-200",
                  active && opt.value === "remove" && "bg-red-500/25 text-red-200",
                  active && opt.value === "relabel" && "bg-primary text-primary-foreground",
                  active && opt.value === "" && "bg-secondary text-foreground",
                  !active && "text-muted-foreground hover:text-foreground"
                )}
              >
                {opt.label}
              </button>
            );
          })}
        </div>

        {dec.action === "relabel" && (
          <input
            type="text"
            value={dec.label}
            onChange={(e) => onSetDecision(item.row, "relabel", e.target.value)}
            placeholder="New label"
            aria-label={`New label for row ${item.row}`}
            className="h-8 w-28 rounded-lg border border-primary/50 bg-background px-2.5 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary"
          />
        )}
      </div>
    );
  };

  const notEvaluatedReason =
    category === "leak" && !dataset.splitEvaluated
      ? "Leakage analysis was Not Evaluated because no Split column was selected for this dataset."
      : category === "conf" && !dataset.labelEvaluated
        ? "Label conflict analysis was Not Evaluated because no evaluated label values were present."
        : null;

  return (
    <section
      aria-label={`${meta.title} record review`}
      className="rounded-2xl border border-border bg-card p-5 sm:p-6 space-y-5"
    >
      {/* Header + Back to Overview */}
      <div className="flex flex-wrap items-start justify-between gap-4 pb-4 border-b border-white/8">
        <div className="space-y-1.5">
          <button
            type="button"
            onClick={onBackToOverview}
            className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-secondary/70 px-3 py-1.5 text-xs font-medium text-foreground hover:border-primary/60 hover:text-primary transition-colors cursor-pointer"
          >
            <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Back to Overview</span>
          </button>
          <div className="flex flex-wrap items-center gap-2.5 pt-1">
            <h2 className="text-xl font-bold tracking-tight">{meta.title}</h2>
            <span className="rounded-full border border-primary/35 bg-primary/15 px-2.5 py-0.5 text-xs font-mono font-semibold text-primary">
              {notEvaluatedReason ? "Not Evaluated" : `${rowCount} rows · ${clusters.length} groups`}
            </span>
          </div>
          <p className="text-sm text-muted-foreground">{meta.subtitle}</p>
        </div>

        <div className="text-xs font-mono text-muted-foreground rounded-xl border border-border bg-background/60 px-3.5 py-2">
          Total decided:{" "}
          <span className="text-foreground font-semibold tabular-nums">
            {decidedCount}
          </span>
        </div>
      </div>

      {/* Category Quick Switcher Pills */}
      <div className="flex flex-wrap gap-1.5">
        {(Object.keys(CATEGORY_META) as IssueCategoryId[]).map((catId) => {
          const active = catId === category;
          const cCount =
            catId === "leak" && !dataset.splitEvaluated
              ? "N/A"
              : catId === "conf" && !dataset.labelEvaluated
                ? "N/A"
                : dataset.counts[catId];
          return (
            <button
              key={catId}
              type="button"
              onClick={() => {
                onSwitchCategory(catId);
                setPage(0);
              }}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs font-medium transition-colors cursor-pointer",
                active
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-border bg-background/50 text-muted-foreground hover:text-foreground"
              )}
            >
              <span>{CATEGORY_META[catId].title}</span>
              <span className="font-mono text-[11px] opacity-80">{cCount}</span>
            </button>
          );
        })}
      </div>

      <AIInsights datasetId={dataset.id} revision={JSON.stringify(dataset.analysis)} category={{
        review: "summary", leak: "leakage", dup: "duplicates", conf: "label_conflicts",
        sim: "similar", miss: "missing_values", fmt: "formatting",
      }[category] as import("@/services/api").AICategory} />

      {/* Filter & Bulk Controls */}
      <div className="flex flex-wrap items-end justify-between gap-3 rounded-xl border border-white/8 bg-background/60 p-3.5">
        <div className="flex flex-wrap items-end gap-3 flex-1">
          <label className="grid gap-1 text-xs text-muted-foreground flex-1 min-w-[200px] max-w-sm">
            <span>Search records</span>
            <div className="relative">
              <Search
                className="h-3.5 w-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2"
                aria-hidden="true"
              />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setPage(0);
                }}
                placeholder="Search text, issue, label, or row #..."
                className="w-full rounded-lg border border-border bg-card pl-8 pr-3 py-1.5 text-sm text-foreground placeholder:text-muted-foreground focus:border-primary focus:outline-none"
              />
            </div>
          </label>

          <label className="grid gap-1 text-xs text-muted-foreground w-28">
            <span>Test split</span>
            <input
              type="text"
              value={testSplitName}
              onChange={(e) => onTestSplitChange(e.target.value)}
              className="rounded-lg border border-border bg-card px-2.5 py-1.5 text-sm text-foreground focus:border-primary focus:outline-none"
            />
          </label>
        </div>

        <button
          type="button"
          onClick={onBulkRemoveTrainLeakage}
          disabled={!dataset.splitEvaluated}
          title="Marks rows in a leakage group whose split is not the test split"
          className="inline-flex items-center gap-1.5 rounded-lg border border-red-400/35 bg-red-500/12 px-3 py-2 text-xs font-medium text-red-200 hover:bg-red-500/20 disabled:opacity-40 cursor-pointer"
        >
          <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
          <span>Remove train-side leakage rows</span>
        </button>
      </div>

      <p className="text-xs text-muted-foreground">
        Bulk removal selects only train/training exact duplicates overlapping the selected test split.
        Validation, development, unknown and missing splits are preserved. Split names ignore case and surrounding whitespace.
      </p>
      {bulkMessage && (
        <div
          role="status"
          className="rounded-xl border border-amber-400/30 bg-amber-500/10 px-3.5 py-2 text-xs text-amber-200"
        >
          {bulkMessage}
        </div>
      )}

      {/* Not Evaluated / Empty State */}
      {notEvaluatedReason ? (
        <div className="rounded-xl border border-border bg-background/60 p-6 text-center space-y-2">
          <div className="text-sm font-semibold text-foreground">
            Not Evaluated
          </div>
          <p className="text-xs text-muted-foreground max-w-md mx-auto">
            {notEvaluatedReason}
          </p>
        </div>
      ) : pageItems.length === 0 ? (
        <div className="rounded-xl border border-border bg-background/60 p-6 text-center text-sm text-muted-foreground">
          No records match this view or search filter.
        </div>
      ) : (
        <div className="space-y-3">
          {pageItems.map((cluster: IssueCluster) => {
            const p = cluster.primary;
            const splitVal = dataset.splits[String(p.row)] || "";
            const isExpanded = Boolean(expandedGroups[cluster.id]);

            return (
              <article
                key={cluster.id}
                className="rounded-xl border border-white/10 bg-background/75 p-4 space-y-3"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-md bg-secondary px-2 py-0.5 text-xs font-mono font-semibold text-foreground">
                      Row #{p.row}
                    </span>
                    <span
                      className={cn(
                        "rounded-full border px-2.5 py-0.5 text-[11px] font-medium",
                        kindBadgeClass(p.kind)
                      )}
                    >
                      {p.issue}
                    </span>
                    {cluster.maxScore !== null && (
                      <span className="rounded-full border border-cyan/30 bg-cyan/10 px-2.5 py-0.5 text-[11px] font-mono text-cyan">
                        Similarity {(cluster.maxScore * 100).toFixed(1)}%
                      </span>
                    )}
                    <span className="rounded-md border border-white/10 bg-white/5 px-2 py-0.5 text-[11px] font-mono text-muted-foreground">
                      Label:{" "}
                      <span className="text-foreground">
                        {dataset.labelEvaluated
                          ? p.label || "—"
                          : "Not Evaluated"}
                      </span>
                    </span>
                    <span className="rounded-md border border-white/10 bg-white/5 px-2 py-0.5 text-[11px] font-mono text-muted-foreground">
                      Split:{" "}
                      <span className="text-foreground">
                        {dataset.splitEvaluated
                          ? splitVal || "—"
                          : "Not Evaluated"}
                      </span>
                    </span>
                  </div>

                  {renderDecisionControls(p)}
                </div>

                <p className="text-sm text-foreground leading-relaxed whitespace-pre-wrap break-words rounded-lg border border-white/6 bg-card/70 px-3.5 py-2.5">
                  {p.text || <span className="italic text-muted-foreground">[empty text]</span>}
                </p>

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    {cluster.related.length > 0 && (
                      <button
                        type="button"
                        aria-expanded={isExpanded}
                        onClick={() => toggleExpanded(cluster.id)}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-secondary/70 px-2.5 py-1 text-xs font-medium text-foreground hover:border-primary/50 cursor-pointer"
                      >
                        {isExpanded ? (
                          <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                        ) : (
                          <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                        )}
                        <span>
                          {isExpanded ? "Hide" : "Show"} related records (
                          {cluster.related.length})
                        </span>
                      </button>
                    )}

                  </div>

                  {p.rel.length > 0 && (
                    <span className="text-[11px] font-mono text-muted-foreground">
                      Linked rows: {p.rel.slice(0, 8).map((r) => `#${r}`).join(", ")}
                      {p.rel.length > 8 ? ` +${p.rel.length - 8} more` : ""}
                    </span>
                  )}
                </div>


                {/* Expanded Related Records */}
                {isExpanded && cluster.related.length > 0 && (
                  <div className="mt-2 space-y-2 border-l-2 border-primary/40 pl-3.5">
                    {cluster.related.map((relItem) => {
                      const relSplit = dataset.splits[String(relItem.row)] || "";
                      const pairScore =
                        p.pairScores[relItem.row] ?? relItem.similarityScore;

                      return (
                        <div
                          key={`${cluster.id}-rel-${relItem.row}`}
                          className="rounded-lg border border-white/8 bg-card p-3 space-y-2"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-2 text-xs">
                              <span className="font-mono font-semibold text-foreground">
                                Row #{relItem.row}
                              </span>
                              <span className="text-muted-foreground">
                                {relItem.issue}
                              </span>
                              {pairScore !== null && pairScore !== undefined && (
                                <span className="rounded-full border border-cyan/30 bg-cyan/10 px-2 py-0.5 text-[10px] font-mono text-cyan">
                                  {(pairScore * 100).toFixed(1)}% match
                                </span>
                              )}
                              <span className="font-mono text-[11px] text-muted-foreground">
                                Label:{" "}
                                {dataset.labelEvaluated
                                  ? relItem.label || "—"
                                  : "Not Evaluated"}
                              </span>
                              <span className="font-mono text-[11px] text-muted-foreground">
                                Split:{" "}
                                {dataset.splitEvaluated
                                  ? relSplit || "—"
                                  : "Not Evaluated"}
                              </span>
                            </div>
                            {renderDecisionControls(relItem)}
                          </div>
                          <p className="text-xs text-foreground/90 whitespace-pre-wrap break-words">
                            {relItem.text}
                          </p>
                        </div>
                      );
                    })}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}

      {/* Pagination */}
      <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-white/8 text-xs">
        <span className="text-muted-foreground font-mono">
          Showing {pageItems.length} of {filteredClusters.length} groups (Page{" "}
          {safePage + 1} of {totalPages})
        </span>
        <div className="flex items-center gap-2">
          <button
            type="button"
            disabled={safePage === 0}
            onClick={() => setPage((p) => Math.max(0, p - 1))}
            className="inline-flex items-center gap-1 rounded-lg border border-border bg-secondary px-3 py-1.5 font-medium disabled:opacity-40 cursor-pointer"
          >
            <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Previous</span>
          </button>
          <button
            type="button"
            disabled={safePage >= totalPages - 1}
            onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
            className="inline-flex items-center gap-1 rounded-lg border border-border bg-secondary px-3 py-1.5 font-medium disabled:opacity-40 cursor-pointer"
          >
            <span>Next</span>
            <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
          </button>
        </div>
      </div>
    </section>
  );
}
