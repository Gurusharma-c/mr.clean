export type IssueCategoryId =
  | "review"
  | "leak"
  | "dup"
  | "conf"
  | "sim"
  | "miss"
  | "fmt";

export type DecisionAction = "" | "keep" | "remove" | "relabel";

export interface DecisionEntry {
  action: DecisionAction;
  label: string;
}

export type DecisionsMap = Record<number, DecisionEntry>;
export type SplitsMap = Record<string, string>;

export interface HealthShare {
  rows: number;
  percent: number;
}

export interface HealthReport {
  total_records: number;
  exact_duplicates: HealthShare;
  similar_candidates: HealthShare;
  possible_leakage: HealthShare | null;
  label_conflicts: HealthShare;
  missing_cells: number;
  class_balance: Record<string, { count: number; percent: number }>;
  script_distribution: Record<string, number>;
  recommended_actions: string[];
  duplicate_groups?: number;
  redundant_duplicate_rows?: number;
  missing_rows?: number;
  missing_text_records?: number;
  review_rows?: number;
}

export interface SimilarPair {
  rows: [number, number];
  type: string;
  score: number;
  negation_warning?: boolean;
  number_warning?: boolean;
}

export interface SemanticPair {
  rows: [number, number];
  score: number;
}

export interface AnalysisReport {
  total_records: number;
  exact_duplicates: number[][];
  label_conflicts: Array<Array<[number, string]>>;
  missing_values: Array<[number, string]>;
  formatting_issues: Array<[number, string[]]>;
  class_balance: Record<string, { count: number; percent: number }>;
  similar_pairs: SimilarPair[];
  semantic_pairs: SemanticPair[];
  similar_groups: number[][];
  group_label_conflicts: Array<Record<string, string>>;
  leakage: Array<Record<string, string>> | string;
  similarity_stats?: {
    unique_texts: number;
    comparisons: number;
    all_pairs: number;
  };
}

export interface DatasetStatus {
  status: "queued" | "running" | "done" | "failed";
  error: string | null;
  progress?: { stage: string; started_at: number; elapsed_seconds: number; completed_at?: number } | null;
}

export interface ImpactMetrics {
  train_rows: number;
  accuracy: number;
  macro_f1: number;
}

export interface ImpactResult {
  original: ImpactMetrics;
  cleaned: ImpactMetrics;
}

export interface CompareBucket {
  count: number;
  examples: unknown[];
}

export interface CompareResult {
  added: CompareBucket;
  removed: CompareBucket;
  relabelled: CompareBucket;
}

export interface ParsedIssueLine {
  row: number;
  issue: string;
  issues: string[];
  rel: number[];
  text: string;
  label: string;
  kind: Exclude<IssueCategoryId, "review">;
  similarityScore: number | null;
  pairScores: Record<number, number>;
}

export interface IssueCluster {
  id: string;
  primary: ParsedIssueLine;
  related: ParsedIssueLine[];
  allRows: number[];
  maxScore: number | null;
}

export interface LoadedDataset {
  id: string;
  health: HealthReport;
  analysis: AnalysisReport;
  splits: SplitsMap;
  rawLines: ParsedIssueLine[];
  byRow: Record<number, ParsedIssueLine>;
  byCategory: Record<IssueCategoryId, ParsedIssueLine[]>;
  clustersByCategory: Record<IssueCategoryId, IssueCluster[]>;
  counts: Record<IssueCategoryId, number>;
  labelEvaluated: boolean;
  splitEvaluated: boolean;
}

export interface UploadParams {
  file: File;
  text: string;
  label: string;
  split: string;
  minhash: boolean;
  semantic: boolean;
}

export class ApiError extends Error {
  constructor(message: string, public status: number) { super(message); }
  get retryable() { return this.status === 0 || this.status === 408 || this.status === 429 || this.status >= 500; }
}

async function apiRequest(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    if (init?.signal?.aborted) throw error;
    if (!(error instanceof TypeError)) throw error;
    throw new ApiError("Cannot reach the API. Check that the backend and frontend servers are running.", 0);
  }
  if (!response.ok) {
    let message = response.statusText || `HTTP ${response.status}`;
    try {
      const data = await response.json();
      if (data && typeof data.detail === "string") {
        message = data.detail;
      }
    } catch {
      // Ignore JSON parse error on non-JSON responses
    }
    throw new ApiError(message, response.status);
  }
  return response;
}

export function parseCSV(text: string): string[][] {
  const cleaned = text.charCodeAt(0) === 0xfeff ? text.slice(1) : text;
  const out: string[][] = [];
  let row: string[] = [];
  let field = "";
  let inQuotes = false;

  for (let i = 0; i < cleaned.length; i++) {
    const c = cleaned[i];
    if (inQuotes) {
      if (c === '"') {
        if (cleaned[i + 1] === '"') {
          field += '"';
          i++;
        } else {
          inQuotes = false;
        }
      } else {
        field += c;
      }
    } else if (c === '"') {
      inQuotes = true;
    } else if (c === ",") {
      row.push(field);
      field = "";
    } else if (c === "\n") {
      row.push(field);
      out.push(row);
      row = [];
      field = "";
    } else if (c === "\r" && cleaned[i + 1] === "\n") {
      // Skip CR before LF
    } else {
      field += c;
    }
  }
  if (field !== "" || row.length > 0) {
    row.push(field);
    out.push(row);
  }
  return out;
}

function quoteCsv(value: unknown): string {
  return `"${String(value ?? "").replace(/"/g, '""')}"`;
}

export function classifyIssueKind(
  issue: string
): Exclude<IssueCategoryId, "review"> {
  if (issue.startsWith("train-test")) return "leak";
  if (issue.startsWith("exact")) return "dup";
  if (issue.includes("label conflict")) return "conf";
  if (issue.startsWith("similar")) return "sim";
  if (issue.startsWith("missing")) return "miss";
  return "fmt";
}

function buildPairScoreLookup(
  analysis: AnalysisReport
): Map<string, number> {
  const map = new Map<string, number>();
  const recordPair = (a: number, b: number, score: number) => {
    const key = a < b ? `${a}:${b}` : `${b}:${a}`;
    const prev = map.get(key);
    if (prev === undefined || score > prev) {
      map.set(key, score);
    }
  };
  for (const pair of analysis.similar_pairs ?? []) {
    if (pair.rows?.length === 2 && typeof pair.score === "number") {
      recordPair(pair.rows[0], pair.rows[1], pair.score);
    }
  }
  for (const pair of analysis.semantic_pairs ?? []) {
    if (pair.rows?.length === 2 && typeof pair.score === "number") {
      recordPair(pair.rows[0], pair.rows[1], pair.score);
    }
  }
  return map;
}

function deduplicateByRow(items: ParsedIssueLine[]): ParsedIssueLine[] {
  const map = new Map<number, ParsedIssueLine>();
  for (const item of items) {
    const existing = map.get(item.row);
    if (!existing) {
      map.set(item.row, {
        ...item,
        issues: [...item.issues],
        rel: [...item.rel],
        pairScores: { ...item.pairScores },
      });
    } else {
      for (const iss of item.issues) {
        if (!existing.issues.includes(iss)) existing.issues.push(iss);
      }
      existing.issue = existing.issues.join(" · ");
      for (const r of item.rel) {
        if (!existing.rel.includes(r)) existing.rel.push(r);
      }
      for (const [k, v] of Object.entries(item.pairScores)) {
        const numKey = Number(k);
        if (
          existing.pairScores[numKey] === undefined ||
          v > existing.pairScores[numKey]
        ) {
          existing.pairScores[numKey] = v;
        }
      }
      if (
        item.similarityScore !== null &&
        (existing.similarityScore === null ||
          item.similarityScore > existing.similarityScore)
      ) {
        existing.similarityScore = item.similarityScore;
      }
    }
  }
  return Array.from(map.values()).sort((a, b) => a.row - b.row);
}

function clusterItems(
  items: ParsedIssueLine[],
  category: IssueCategoryId,
  byRow: Record<number, ParsedIssueLine>
): IssueCluster[] {
  if (items.length === 0) return [];
  const itemByRow = new Map<number, ParsedIssueLine>();
  for (const item of items) {
    itemByRow.set(item.row, item);
  }

  // Union-find across rows present in this category via their related row references
  const parent = new Map<number, number>();
  const find = (x: number): number => {
    let cur = x;
    while (parent.get(cur) !== cur) {
      cur = parent.get(cur)!;
    }
    let walk = x;
    while (walk !== cur) {
      const nxt = parent.get(walk)!;
      parent.set(walk, cur);
      walk = nxt;
    }
    return cur;
  };
  const union = (a: number, b: number) => {
    const ra = find(a);
    const rb = find(b);
    if (ra !== rb) {
      if (ra < rb) parent.set(rb, ra);
      else parent.set(ra, rb);
    }
  };

  for (const item of items) {
    parent.set(item.row, item.row);
  }
  for (const item of items) {
    for (const relRow of item.rel) {
      if (itemByRow.has(relRow)) {
        union(item.row, relRow);
      }
    }
  }

  const groups = new Map<number, ParsedIssueLine[]>();
  for (const item of items) {
    const root = find(item.row);
    const bucket = groups.get(root) ?? [];
    bucket.push(item);
    groups.set(root, bucket);
  }

  const clusters: IssueCluster[] = [];
  for (const [, members] of groups) {
    members.sort((a, b) => a.row - b.row);
    const primary = members[0];
    const memberRows = new Set(members.map((m) => m.row));

    // Also include related rows not directly flagged in this subset (if known in byRow)
    const extraRelated: ParsedIssueLine[] = [];
    for (const relRow of primary.rel) {
      if (!memberRows.has(relRow) && byRow[relRow]) {
        memberRows.add(relRow);
        extraRelated.push(byRow[relRow]);
      }
    }

    const related = [...members.slice(1), ...extraRelated].sort(
      (a, b) => a.row - b.row
    );
    const scores = [primary, ...related]
      .map((m) => m.similarityScore)
      .filter((s): s is number => s !== null);
    const maxScore = scores.length > 0 ? Math.max(...scores) : null;

    clusters.push({
      id: `${category}-${primary.row}`,
      primary,
      related,
      allRows: Array.from(memberRows).sort((a, b) => a - b),
      maxScore,
    });
  }

  return clusters.sort((a, b) => a.primary.row - b.primary.row);
}

export async function inspectDatasetColumns(file: File, signal?: AbortSignal): Promise<string[]> {
  const fd = new FormData();
  fd.append("file", file);
  const data = await datasetRead<{ columns: string[] }>("/datasets/columns", (res) => res.json(), signal,
    { method: "POST", body: fd });
  if (!Array.isArray(data.columns) || !data.columns.length ||
      data.columns.some((column: unknown) => typeof column !== "string" || !column.trim())) {
    throw new Error("The dataset has no valid column headers.");
  }
  return data.columns;
}

export function validateColumnSelection(
  columns: string[], text: string, label: string, split: string
): void {
  for (const [role, column] of [["text", text], ["label", label]]) {
    if (!column.trim()) throw new Error("Select a " + role + " column before starting analysis.");
    if (!columns.includes(column)) throw new Error("The selected " + role + " column is not in this dataset.");
  }
  if (split && !columns.includes(split)) {
    throw new Error("The selected split column is not in this dataset.");
  }
}

export async function getLeakageRemovals(id: string, test: string): Promise<number[]> {
  const query = new URLSearchParams({ test });
  const response = await apiRequest("/datasets/" + encodeURIComponent(id) + "/leakage-removals?" + query);
  return (await response.json()).rows;
}

export async function uploadDataset(
  params: UploadParams, signal?: AbortSignal
): Promise<{ id: string; status: string }> {
  const fd = new FormData();
  fd.append("file", params.file);
  const qs = new URLSearchParams({
    text: params.text,
    label: params.label,
    split: params.split,
    minhash: String(params.minhash),
    semantic: String(params.semantic),
  });
  return datasetRead(`/datasets?${qs.toString()}`, (res) => res.json(), signal, {
    method: "POST",
    body: fd,
  });
}

// Bound each read, including consumption of its body. Cancelling the owning
// component also cancels these requests; uploads/exports are not retried here.
async function datasetRead<T>(
  path: string,
  read: (response: Response) => Promise<T>,
  signal?: AbortSignal,
  init?: RequestInit
): Promise<T> {
  const controller = new AbortController();
  const cancel = () => controller.abort(signal?.reason);
  if (signal?.aborted) cancel();
  else signal?.addEventListener("abort", cancel, { once: true });
  let timedOut = false;
  const timeout = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, 30_000);
  try {
    return await read(await apiRequest(path, {
      ...init,
      signal: controller.signal,
      cache: "no-store",
    }));
  } catch (error) {
    if (timedOut) throw new ApiError(`Request timed out: ${path}. Check the connection and retry.`, 408);
    throw error;
  } finally {
    clearTimeout(timeout);
    signal?.removeEventListener("abort", cancel);
  }
}

export async function getDatasetStatus(id: string, signal?: AbortSignal): Promise<DatasetStatus> {
  const result = await datasetRead<DatasetStatus>(
    `/datasets/${encodeURIComponent(id)}/status`, (res) => res.json(), signal
  );
  if (!result || !["queued", "running", "done", "failed"].includes(result.status)) {
    throw new Error("The server returned an unexpected dataset status.");
  }
  return result;
}

export async function loadFullDataset(
  id: string,
  opts?: { labelColumn?: string; splitColumn?: string },
  signal?: AbortSignal
): Promise<LoadedDataset> {
  const encodedId = encodeURIComponent(id);
  const requests = new AbortController();
  const cancel = () => requests.abort(signal?.reason);
  if (signal?.aborted) cancel();
  else signal?.addEventListener("abort", cancel, { once: true });
  let payload: [HealthReport, AnalysisReport, string, SplitsMap];
  try {
    payload = await Promise.all([
      datasetRead(`/datasets/${encodedId}/health`, (res) => res.json(), requests.signal),
      datasetRead(`/datasets/${encodedId}/analysis`, (res) => res.json(), requests.signal),
      datasetRead(`/datasets/${encodedId}/files/issues_report.csv`, (res) => res.text(), requests.signal),
      datasetRead(`/datasets/${encodedId}/splits`, (res) => res.json(), requests.signal),
    ]);
  } finally {
    requests.abort();
    signal?.removeEventListener("abort", cancel);
  }
  const [health, analysis, csvText, splits] = payload;

  const pairScoreMap = buildPairScoreLookup(analysis);
  const parsedRows = parseCSV(csvText);
  if (parsedRows[0]?.slice(0, 5).join(",") !== "row,issue,related_rows,text,label") {
    throw new Error("The API returned an invalid issue-report header.");
  }

  const rawLines: ParsedIssueLine[] = parsedRows
    .slice(1)
    .filter((r) => r.some((cell) => cell !== ""))
    .map((r) => {
      const rowNum = Number(r[0]);
      if (r.length < 5 || !Number.isSafeInteger(rowNum) || rowNum < 1 || rowNum > health.total_records) {
        throw new Error("The API issue report contains an invalid data row.");
      }
      const issue = r[1] || "";
      const rel = (r[2] || "")
        .split(" ")
        .filter(Boolean)
        .map(Number);
      if (rel.some((n) => !Number.isSafeInteger(n) || n < 1 || n > health.total_records)) {
        throw new Error("The API issue report contains an invalid related row.");
      }
      const pairScores: Record<number, number> = {};
      let bestScore: number | null = null;
      for (const other of rel) {
        const key = rowNum < other ? `${rowNum}:${other}` : `${other}:${rowNum}`;
        const score = pairScoreMap.get(key);
        if (score !== undefined) {
          pairScores[other] = score;
          if (bestScore === null || score > bestScore) {
            bestScore = score;
          }
        }
      }
      return {
        row: rowNum,
        issue,
        issues: [issue],
        rel,
        text: r[3] || "",
        label: r[4] || "",
        kind: classifyIssueKind(issue),
        similarityScore: bestScore,
        pairScores,
      };
    });

  const byRow: Record<number, ParsedIssueLine> = {};
  for (const line of rawLines) {
    if (!byRow[line.row]) {
      byRow[line.row] = line;
    } else {
      for (const iss of line.issues) {
        if (!byRow[line.row].issues.includes(iss)) {
          byRow[line.row].issues.push(iss);
        }
      }
      for (const r of line.rel) {
        if (!byRow[line.row].rel.includes(r)) {
          byRow[line.row].rel.push(r);
        }
      }
    }
  }

  const byCategory: Record<IssueCategoryId, ParsedIssueLine[]> = {
    review: deduplicateByRow(rawLines.filter((l) => l.kind !== "fmt")),
    leak: deduplicateByRow(rawLines.filter((l) => l.kind === "leak")),
    dup: deduplicateByRow(rawLines.filter((l) => l.kind === "dup")),
    conf: deduplicateByRow(rawLines.filter((l) => l.kind === "conf")),
    sim: deduplicateByRow(rawLines.filter((l) => l.kind === "sim")),
    miss: deduplicateByRow(rawLines.filter((l) => l.kind === "miss")),
    fmt: deduplicateByRow(rawLines.filter((l) => l.kind === "fmt")),
  };

  const clustersByCategory: Record<IssueCategoryId, IssueCluster[]> = {
    review: clusterItems(byCategory.review, "review", byRow),
    leak: clusterItems(byCategory.leak, "leak", byRow),
    dup: clusterItems(byCategory.dup, "dup", byRow),
    conf: clusterItems(byCategory.conf, "conf", byRow),
    sim: clusterItems(byCategory.sim, "sim", byRow),
    miss: clusterItems(byCategory.miss, "miss", byRow),
    fmt: clusterItems(byCategory.fmt, "fmt", byRow),
  };

  const counts: Record<IssueCategoryId, number> = {
    review: byCategory.review.length,
    leak: byCategory.leak.length,
    dup: byCategory.dup.length,
    conf: byCategory.conf.length,
    sim: byCategory.sim.length,
    miss: byCategory.miss.length,
    fmt: byCategory.fmt.length,
  };

  const splitEvaluated =
    health.possible_leakage !== null && Array.isArray(analysis.leakage);

  const hasNonEmptyLabelOption =
    opts?.labelColumn === undefined || opts.labelColumn.trim().length > 0;
  const labelEvaluated =
    hasNonEmptyLabelOption && Object.keys(health.class_balance || {}).length > 0;

  return {
    id,
    health,
    analysis,
    splits,
    rawLines,
    byRow,
    byCategory,
    clustersByCategory,
    counts,
    labelEvaluated: labelEvaluated || byCategory.conf.length > 0,
    splitEvaluated:
      splitEvaluated ||
      (opts?.splitColumn !== undefined && opts.splitColumn.trim().length > 0 && Array.isArray(analysis.leakage)),
  };
}

export async function explainRowIssue(
  datasetId: string,
  row: number,
  issue: string
): Promise<{ explanation: string }> {
  const qs = new URLSearchParams({ issue });
  const res = await apiRequest(
    `/datasets/${encodeURIComponent(datasetId)}/rows/${row}/explain?${qs.toString()}`,
    { method: "POST" }
  );
  return res.json();
}

export type AILanguage = "English" | "Tamil" | "Tanglish";
export type AICategory = "duplicates" | "similar" | "missing_values" | "leakage" |
  "label_conflicts" | "class_balance" | "formatting" | "multilingual" | "summary";
export const AI_PROMPT_VERSION = "mrclean-polish-v3";
export const AI_SCHEMA_VERSION = "mrclean-insights-v3";
export interface AIExplanation {
  title: string;
  summary: string;
  why_it_happened: string[];
  evidence_explanation: string[];
  dataset_impact: string[];
  machine_learning_impact: string[];
  corrective_actions: string[];
  preventive_measures: string[];
  verification_steps: string[];
}
export interface AIInsight {
  prompt_version: string;
  schema_version: string;
  dataset_id: string;
  analysis_revision: string;
  issue_type: AICategory;
  language: AILanguage;
  source: "gemini" | "rule_based";
  model: string | null;
  cached: boolean;
  error_category: string | null;
  notice: string | null;
  explanation: AIExplanation;
  issue_explanations: { issue_type: AICategory; explanation: AIExplanation }[];
  finding_details: AIFinding[];
  verified_metrics: {
    issue_type: AICategory;
    total_records: number;
    leakage_evaluated: boolean;
    findings: Record<string, Record<string, unknown>>;
  };
}

export interface AIFinding {
  issue_type: AICategory;
  title: string;
  status: "detected" | "clear" | "not_evaluated" | "information";
  severity: "high" | "medium" | "low" | "info";
  affected_records: number | null;
  percentage: number | null;
  method: string;
  facts: string[];
  limitations: string[];
  columns: { name: string; count: number; role: string }[];
  classes: { name: string; count: number; alias: string }[];
  metrics: Record<string, number | null>;
}

export interface AIStatus {
  enabled: boolean;
  configured: boolean;
  provider: "gemini";
  model: string;
  connectivity: "verified" | "not_verified";
}

export async function getAIStatus(signal: AbortSignal): Promise<AIStatus> {
  const response = await apiRequest("/api/ai/status", { signal: AbortSignal.any([signal, AbortSignal.timeout(5000)]) });
  return response.json();
}

export async function requestAIInsight(datasetId: string, category: AICategory, language: AILanguage,
  signal: AbortSignal, retry = false): Promise<AIInsight> {
  const response = await apiRequest(`/api/ai/${category === "summary" ? "summary" : "explain"}`, {
    method: "POST", signal, headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ dataset_id: datasetId, language, ...(retry ? { retry: true } : {}), ...(category === "summary" ? {} : { issue_type: category }) }),
  });
  return response.json();
}

export function aiReportUrl(datasetId: string, language: AILanguage, category?: AICategory): string {
  return `/datasets/${encodeURIComponent(datasetId)}/ai-report?language=${encodeURIComponent(language)}${category ? `&issue_type=${encodeURIComponent(category)}` : ""}`;
}

export function buildDecisionsCsv(
  decisions: DecisionsMap,
  byRow: Record<number, ParsedIssueLine>
): { blob: Blob; count: number } {
  const entries = Object.entries(decisions).filter(
    ([rowKey, dec]) => dec.action && byRow[Number(rowKey)]
  );
  const head = "row,issue,related_rows,text,label,action,new_label";
  const body = entries.map(([rowKey, dec]) => {
    const line = byRow[Number(rowKey)];
    return [
      rowKey,
      line.issue,
      line.rel.join(" "),
      line.text,
      line.label,
      dec.action,
      dec.action === "relabel" ? dec.label : "",
    ]
      .map(quoteCsv)
      .join(",");
  });
  const csv = [head, ...body].join("\r\n") + "\r\n";
  return {
    blob: new Blob([csv], { type: "text/csv" }),
    count: entries.length,
  };
}

export interface ExportEntry {
  export_id?: string;
  applied_at: string;
  decisions?: unknown[];
}

export interface ApplyResponse {
  status: string;
  export_id?: string;
  applied_at?: string;
  replayed?: boolean;
  warnings?: string[];
}

export async function getExportHistory(id: string): Promise<ExportEntry[]> {
  const response = await apiRequest("/datasets/" + encodeURIComponent(id) + "/exports");
  return response.json();
}

export function getExportFileUrl(id: string, exportId: string, name: "cleaned_dataset.csv" | "audit_log.json"): string {
  return "/datasets/" + encodeURIComponent(id) + "/exports/" + encodeURIComponent(exportId) + "/" + name;
}

export async function applyDatasetDecisions(
  datasetId: string,
  decisions: DecisionsMap,
  byRow: Record<number, ParsedIssueLine>,
  options?: { requestId?: string; onResult?: (result: ApplyResponse) => void }
): Promise<number> {
  const { blob, count } = buildDecisionsCsv(decisions, byRow);
  const fd = new FormData();
  fd.append("file", blob, "decisions.csv");
  const response = await apiRequest(`/datasets/${encodeURIComponent(datasetId)}/decisions`, {
    method: "POST",
    body: fd,
    headers: options?.requestId ? { "Idempotency-Key": options.requestId } : undefined,
  });
  options?.onResult?.(await response.json());
  return count;
}

export async function downloadLeakFreeCsv(
  datasetId: string,
  testSplit: string
): Promise<Blob> {
  const res = await apiRequest(
    `/datasets/${encodeURIComponent(datasetId)}/leak_free_dataset.csv?test=${encodeURIComponent(testSplit)}`
  );
  return res.blob();
}

export async function runImpactCheck(
  datasetId: string,
  testSplit: string
): Promise<ImpactResult> {
  const res = await apiRequest(
    `/datasets/${encodeURIComponent(datasetId)}/impact?test=${encodeURIComponent(testSplit)}`
  );
  return res.json();
}

export async function compareDatasetVersions(
  oldId: string,
  newId: string
): Promise<CompareResult> {
  const res = await apiRequest(
    `/compare?old=${encodeURIComponent(oldId.trim())}&new=${encodeURIComponent(newId)}`
  );
  return res.json();
}

export function getDatasetFileUrl(
  datasetId: string,
  filename:
    | "cleaned_dataset.csv"
    | "audit_log.json"
    | "issues_report.csv"
    | "quality_report.pdf"
    | "original_dataset.csv"
): string {
  return `/datasets/${encodeURIComponent(datasetId)}/files/${filename}`;
}
