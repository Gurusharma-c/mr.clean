import {
  AlertTriangle,
  Copy,
  FileWarning,
  GitCompareArrows,
  HelpCircle,
  Inbox,
  Layers,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import {
  MorphingCardStack,
  type CardData,
} from "@/components/ui/morphing-card-stack";
import type { IssueCategoryId, LoadedDataset } from "@/services/api";
import { AIInsights } from "./AIInsights";

interface IssueOverviewProps {
  dataset: LoadedDataset;
  selectedCategory: IssueCategoryId | null;
  onSelectCategory: (category: IssueCategoryId) => void;
}

interface ParsedRecommendation {
  severity: "HIGH" | "MEDIUM" | "INFO";
  title: string;
  explanation: string;
}

function parseRecommendation(raw: string): ParsedRecommendation {
  const trimmed = raw.trim();
  const isHigh = /^high:/i.test(trimmed);
  const isMedium = /^medium:/i.test(trimmed);
  const severity: ParsedRecommendation["severity"] = isHigh
    ? "HIGH"
    : isMedium
      ? "MEDIUM"
      : "INFO";
  const body = trimmed.replace(/^(high|medium):\s*/i, "");
  const lower = body.toLowerCase();

  if (lower.includes("train-test leakage")) {
    return {
      severity,
      title: "Inspect train-test leakage",
      explanation:
        "Shared or near-identical records across train and test splits inflate evaluation metrics.",
    };
  }
  if (lower.includes("different labels")) {
    return {
      severity,
      title: "Review similar records with different labels",
      explanation:
        "Matching texts carry conflicting labels that confuse supervised training.",
    };
  }
  if (lower.includes("duplicate records")) {
    return {
      severity,
      title: "Review duplicate records",
      explanation:
        "Repeated texts can skew class weights and over-represent memorized examples.",
    };
  }
  if (lower.includes("imbalanced")) {
    return {
      severity,
      title: "Check class imbalance and consider macro F1",
      explanation:
        "Dominant labels outweigh minority classes; track macro F1 alongside accuracy.",
    };
  }
  return {
    severity,
    title: body.charAt(0).toUpperCase() + body.slice(1),
    explanation: raw,
  };
}

export function IssueOverview({
  dataset,
  selectedCategory,
  onSelectCategory,
}: IssueOverviewProps) {
  const { health, counts, labelEvaluated, splitEvaluated } = dataset;

  const cards: CardData[] = [
    {
      id: "review",
      title: "Needs Review",
      description:
        "Unique flagged rows across leakage, duplicates, conflicts, similarity and missing values. Formatting-only rows are excluded.",
      icon: <Inbox className="h-5 w-5" />,
      count: counts.review,
      countLabel: counts.review === 1 ? "record" : "records",
      severity: counts.review > 0 ? "medium" : "neutral",
    },
    {
      id: "leak",
      title: "Leakage",
      description: splitEvaluated
        ? "Cross-split overlap between training and evaluation partitions."
        : "Split column was not selected, so cross-split leakage was not evaluated.",
      icon: <ShieldAlert className="h-5 w-5" />,
      count: splitEvaluated ? counts.leak : null,
      countLabel: counts.leak === 1 ? "record" : "records",
      notEvaluated: !splitEvaluated,
      severity: !splitEvaluated
        ? "neutral"
        : counts.leak > 0
          ? "high"
          : "neutral",
    },
    {
      id: "dup",
      title: "Duplicates",
      description:
        "Rows belonging to exact duplicate groups after lyric-list parsing, Unicode and whitespace normalization; not the number of groups or redundant rows.",
      icon: <Copy className="h-5 w-5" />,
      count: counts.dup,
      countLabel: counts.dup === 1 ? "record" : "records",
      severity: counts.dup > 0 ? "medium" : "neutral",
    },
    {
      id: "conf",
      title: "Label Conflicts",
      description: labelEvaluated
        ? "Identical or similar texts carrying contradictory ground-truth labels."
        : "No evaluated labels found in this dataset.",
      icon: <AlertTriangle className="h-5 w-5" />,
      count: labelEvaluated ? counts.conf : null,
      countLabel: counts.conf === 1 ? "record" : "records",
      notEvaluated: !labelEvaluated,
      severity: !labelEvaluated
        ? "neutral"
        : counts.conf > 0
          ? "high"
          : "neutral",
    },
    {
      id: "sim",
      title: "Similar Records",
      description:
        "Rows in similarity groups, including exact duplicates, and uncertain or semantic candidates. Categories can overlap.",
      icon: <GitCompareArrows className="h-5 w-5" />,
      count: counts.sim,
      countLabel: counts.sim === 1 ? "record" : "records",
      severity: counts.sim > 0 ? "low" : "neutral",
    },
    {
      id: "miss",
      title: "Missing Values",
      description:
        "Rows containing missing cells, including empty lyric lists. The summary counts cells across all columns.",
      icon: <HelpCircle className="h-5 w-5" />,
      count: counts.miss,
      countLabel: counts.miss === 1 ? "record" : "records",
      severity: counts.miss > 0 ? "medium" : "neutral",
    },
    {
      id: "fmt",
      title: "Formatting Issues",
      description:
        "Leading/trailing spaces, repeated whitespace or non-NFC Unicode sequences.",
      icon: <FileWarning className="h-5 w-5" />,
      count: counts.fmt,
      countLabel: counts.fmt === 1 ? "record" : "records",
      severity: counts.fmt > 0 ? "low" : "neutral",
    },
  ];

  const parsedRecommendations = (health.recommended_actions ?? []).map(
    parseRecommendation
  );
  const reviewFirst = parsedRecommendations.filter((r) => r.severity === "HIGH");
  const reviewNext = parsedRecommendations.filter((r) => r.severity !== "HIGH");

  const classEntries = Object.entries(health.class_balance ?? {});
  const maxClassCount = Math.max(
    1,
    ...classEntries.map(([, val]) => val.count)
  );
  const scriptEntries = Object.entries(health.script_distribution ?? {});
  const scriptTotal = scriptEntries.reduce((total, [, count]) => total + count, 0);

  return (
    <div className="space-y-6">
      {/* Top Dataset Health Strip */}
      <section
        aria-label="Dataset health summary"
        className="rounded-2xl border border-border bg-card p-5 sm:p-6"
      >
        <div className="flex flex-wrap items-center justify-between gap-3 mb-4">
          <div>
            <p className="text-[11px] font-mono uppercase tracking-[0.18em] text-primary">
              Dataset Health
            </p>
            <h2 className="text-lg font-semibold text-foreground mt-0.5">
              Diagnostic Summary
            </h2>
          </div>
          <span className="rounded-full border border-border bg-secondary px-3 py-1 text-xs font-mono text-muted-foreground">
            ID: {dataset.id}
          </span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
          <div className="rounded-xl border border-white/8 bg-background/70 p-3.5 border-l-4 border-l-white/25">
            <div className="text-xl font-bold tabular-nums">
              {health.total_records}
            </div>
            <div className="text-xs text-muted-foreground mt-0.5">
              Total records
            </div>
          </div>

          <div
            className={`rounded-xl border border-white/8 bg-background/70 p-3.5 border-l-4 ${
              splitEvaluated && health.possible_leakage?.rows
                ? "border-l-red-400"
                : "border-l-white/20"
            }`}
          >
            <div className="text-xl font-bold tabular-nums">
              {splitEvaluated && health.possible_leakage
                ? `${health.possible_leakage.rows}`
                : "Not Evaluated"}
            </div>
            <div className="text-xs text-muted-foreground mt-0.5">
              {splitEvaluated && health.possible_leakage
                ? `Leakage (${health.possible_leakage.percent}%)`
                : "Leakage (no split)"}
            </div>
          </div>

          <div title={`${health.duplicate_groups ?? dataset.analysis.exact_duplicates.length} groups; ${health.redundant_duplicate_rows ?? dataset.analysis.exact_duplicates.reduce((n, group) => n + group.length - 1, 0)} redundant rows. Count shows all member rows.`}
            className="rounded-xl border border-white/8 bg-background/70 p-3.5 border-l-4 border-l-amber-400">
            <div className="text-xl font-bold tabular-nums">
              {health.exact_duplicates.rows}
            </div>
            <div className="text-xs text-muted-foreground mt-0.5">
              Duplicates ({health.exact_duplicates.percent}%)
            </div>
          </div>

          <div
            className={`rounded-xl border border-white/8 bg-background/70 p-3.5 border-l-4 ${
              labelEvaluated && health.label_conflicts.rows
                ? "border-l-red-400"
                : "border-l-white/20"
            }`}
          >
            <div className="text-xl font-bold tabular-nums">
              {labelEvaluated ? health.label_conflicts.rows : "Not Evaluated"}
            </div>
            <div className="text-xs text-muted-foreground mt-0.5">
              {labelEvaluated
                ? `Label conflicts (${health.label_conflicts.percent}%)`
                : "Label conflicts"}
            </div>
          </div>

          <div title={`${dataset.analysis.similar_pairs.length + dataset.analysis.semantic_pairs.length} reported near/semantic pairs. Count shows unique similarity-review rows; it can include exact duplicates.`}
            className="rounded-xl border border-white/8 bg-background/70 p-3.5 border-l-4 border-l-sky-400">
            <div className="text-xl font-bold tabular-nums">
              {health.similar_candidates.rows}
            </div>
            <div className="text-xs text-muted-foreground mt-0.5">
              Similar ({health.similar_candidates.percent}%)
            </div>
          </div>

          <div title={`Missing cells across every column; ${health.missing_rows ?? counts.miss} affected rows.`}
            className="rounded-xl border border-white/8 bg-background/70 p-3.5 border-l-4 border-l-primary">
            <div className="text-xl font-bold tabular-nums">
              {health.missing_cells}
            </div>
            <div className="text-xs text-muted-foreground mt-0.5">
              Missing cells
            </div>
          </div>
        </div>
      </section>

      {/* Interactive Morphing Card Stack — Dataset Issue Overview */}
      <section
        aria-label="Dataset Issue Overview"
        className="rounded-2xl border border-border bg-card p-5 sm:p-6"
      >
        <div className="flex flex-wrap items-start justify-between gap-3 mb-5">
          <div>
            <p className="text-[11px] font-mono uppercase tracking-[0.18em] text-primary inline-flex items-center gap-1.5">
              <Layers className="h-3.5 w-3.5" aria-hidden="true" />
              Dataset Issue Overview
            </p>
            <h2 className="text-xl font-bold tracking-tight mt-1">
              Explore issues by category
            </h2>
            <p className="text-sm text-muted-foreground mt-1">
              Switch between Stack, Grid, or List view and select any category to
              inspect its grouped records.
            </p>
          </div>
          <div className="rounded-xl border border-border bg-background/60 px-3.5 py-2 text-xs font-mono text-muted-foreground">
            Unique rows needing review:{" "}
            <span className="text-foreground font-semibold">
              {counts.review}
            </span>
          </div>
        </div>

        <MorphingCardStack
          cards={cards}
          defaultLayout="grid"
          selectedId={selectedCategory}
          onCardClick={(card) => onSelectCategory(card.id as IssueCategoryId)}
        />
      </section>

      {/* Recommendations + Class Balance & Script Mix */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Redesigned Recommendations */}
        <section
          aria-label="Recommended actions"
          className="rounded-2xl border border-border bg-card p-5 sm:p-6 space-y-5"
        >
          <div className="flex items-center justify-between gap-2">
            <div>
              <p className="text-[11px] font-mono uppercase tracking-[0.18em] text-primary">
                Prioritized Guidance
              </p>
              <h2 className="text-lg font-semibold mt-0.5">Recommendations</h2>
            </div>
            <Sparkles
              className="h-4 w-4 text-primary shrink-0"
              aria-hidden="true"
            />
          </div>

          <AIInsights datasetId={dataset.id} revision={JSON.stringify(dataset.analysis)} category="summary" />
          <AIInsights datasetId={dataset.id} revision={JSON.stringify(dataset.analysis)} category="class_balance" />
          <AIInsights datasetId={dataset.id} revision={JSON.stringify(dataset.analysis)} category="multilingual" />
          {parsedRecommendations.length === 0 ? (
            <div className="rounded-xl border border-white/8 bg-background/60 p-4 text-sm text-muted-foreground">
              No high or medium review warnings were triggered by this dataset.
            </div>
          ) : (
            <div className="space-y-4">
              {reviewFirst.length > 0 && (
                <div className="space-y-2.5">
                  <h3 className="text-[11px] font-mono font-semibold uppercase tracking-[0.18em] text-red-300">
                    REVIEW FIRST
                  </h3>
                  <ul className="space-y-2">
                    {reviewFirst.map((rec, idx) => (
                      <li
                        key={`high-${idx}`}
                        className="flex items-start justify-between gap-3 rounded-xl border border-red-400/20 bg-background/60 p-3.5"
                      >
                        <div className="min-w-0">
                          <div className="text-sm font-semibold text-foreground">
                            {rec.title}
                          </div>
                          <p className="text-xs text-muted-foreground mt-1 leading-relaxed">
                            {rec.explanation}
                          </p>
                        </div>
                        <span className="shrink-0 rounded-md border border-red-400/35 bg-red-500/15 px-2 py-0.5 text-[10px] font-mono font-bold tracking-wider text-red-300">
                          HIGH
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {reviewNext.length > 0 && (
                <div className="space-y-2.5">
                  <h3 className="text-[11px] font-mono font-semibold uppercase tracking-[0.18em] text-amber-300">
                    REVIEW NEXT
                  </h3>
                  <ul className="space-y-2">
                    {reviewNext.map((rec, idx) => (
                      <li
                        key={`med-${idx}`}
                        className="flex items-start justify-between gap-3 rounded-xl border border-amber-400/20 bg-background/60 p-3.5"
                      >
                        <div className="min-w-0">
                          <div className="text-sm font-semibold text-foreground">
                            {rec.title}
                          </div>
                          <p className="text-xs text-muted-foreground mt-1 leading-relaxed">
                            {rec.explanation}
                          </p>
                        </div>
                        <span className="shrink-0 rounded-md border border-amber-400/35 bg-amber-500/15 px-2 py-0.5 text-[10px] font-mono font-bold tracking-wider text-amber-300">
                          {rec.severity}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </section>

        {/* Class Balance & Script Distribution */}
        <section
          aria-label="Class balance and script mix"
          className="rounded-2xl border border-border bg-card p-5 sm:p-6 space-y-5"
        >
          <div>
            <p className="text-[11px] font-mono uppercase tracking-[0.18em] text-cyan">
              Distribution
            </p>
            <h2 className="text-lg font-semibold mt-0.5">
              Label Balance &amp; Script Mix
            </h2>
          </div>

          <div className="space-y-2.5">
            <h3 className="text-xs font-mono uppercase tracking-wider text-muted-foreground">
              Class balance
            </h3>
            {!labelEvaluated || classEntries.length === 0 ? (
              <div className="rounded-xl border border-white/8 bg-background/60 px-3.5 py-2.5 text-xs font-mono text-muted-foreground">
                Not Evaluated — no label values available
              </div>
            ) : (
              <div className="space-y-2">
                {classEntries.map(([labelName, info]) => (
                  <div
                    key={labelName}
                    className="grid grid-cols-[110px_1fr_92px] items-center gap-3 text-xs"
                  >
                    <span className="truncate font-medium text-foreground">
                      {labelName}
                    </span>
                    <div className="h-2 rounded-full bg-white/8 overflow-hidden">
                      <div
                        className="h-full rounded-full bg-gradient-to-r from-primary to-cyan"
                        style={{
                          width: `${(100 * info.count) / maxClassCount}%`,
                        }}
                      />
                    </div>
                    <span className="text-right font-mono text-muted-foreground tabular-nums">
                      {info.count} ({info.percent}%)
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="space-y-2.5 pt-3 border-t border-white/8">
            <h3 className="text-xs font-mono uppercase tracking-wider text-muted-foreground">
              Script distribution ({scriptTotal} non-empty records)
            </h3>
            <div className="flex flex-wrap gap-2">
              {scriptEntries.map(([scriptName, count]) => (
                <div
                  key={scriptName}
                  className="inline-flex items-center gap-2 rounded-lg border border-border bg-background/70 px-3 py-1.5 text-xs"
                >
                  <span className="text-muted-foreground">{scriptName}</span>
                  <span className="font-mono font-semibold text-foreground tabular-nums">
                    {count}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
