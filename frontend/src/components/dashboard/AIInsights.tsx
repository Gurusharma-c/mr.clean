import { useLayoutEffect, useRef, useState } from "react";
import { Copy, RotateCcw, Sparkles, X } from "lucide-react";
import { aiReportUrl, getAIStatus, requestAIInsight, AI_PROMPT_VERSION, AI_SCHEMA_VERSION, type AICategory, type AIInsight, type AILanguage, type AIStatus } from "@/services/api";
import { EXPLANATION_SECTIONS, STATUS_TEXT, SEVERITY_TEXT, cleanLines, findingLines, formatAIExplanation, narrativeFor, sectionGroups } from "@/services/aiPresentation";

const buttonClass = "inline-flex items-center gap-1.5 rounded-lg border border-primary/35 px-3 py-1.5 text-xs text-primary hover:bg-primary/10 disabled:opacity-50 cursor-pointer";
const currentFormat = (value: AIInsight | null): value is AIInsight => Boolean(value && value.prompt_version === AI_PROMPT_VERSION &&
  value.schema_version === AI_SCHEMA_VERSION && Array.isArray(value.finding_details) && Array.isArray(value.issue_explanations));

function Lines({ values }: { values: string[] }) {
  const lines = cleanLines(values);
  return lines.length ? <ul className="mt-2 pl-4 list-disc space-y-1.5 leading-relaxed">{lines.map((line, i) => <li key={i}>{line}</li>)}</ul> : null;
}

function InsightContent({ result }: { result: AIInsight }) {
  const limitations = [...new Set(result.finding_details.flatMap((finding) => finding.limitations))];
  return <div className="space-y-6" data-ai-explanation>
    <section><h4 className="font-semibold text-base">Executive Summary</h4>{"\n"}
      <p className="mt-2 leading-relaxed">{result.explanation.summary}</p>
      <p className="mt-2 text-xs text-muted-foreground">Total records: {result.verified_metrics.total_records} · Leakage: {result.verified_metrics.leakage_evaluated ? "Evaluated" : "Not Evaluated"}</p>
    </section>
    <section className="space-y-3"><h4 className="font-semibold text-base">Priority Findings</h4>{"\n"}
      {result.finding_details.map((finding, i) => {
        const narrative = narrativeFor(result, finding);
        return <details key={finding.issue_type} open={i === 0 && finding.status === "detected"} className="rounded-xl border border-border bg-card/60 p-3.5" data-finding={finding.issue_type}>
          <summary className="cursor-pointer font-medium leading-relaxed"><span>{finding.title}</span>{" · "}
            <span className={finding.status === "detected" ? "text-primary" : "text-muted-foreground"}>{STATUS_TEXT[finding.status]}</span>
            {finding.status === "detected" && <>{" "}<span className="ml-2 inline-block rounded border border-primary/30 px-1.5 py-0.5 text-xs text-primary">{SEVERITY_TEXT[finding.severity]} priority</span></>}
          </summary>{"\n"}
          <Lines values={findingLines(finding, false)} />
          {finding.classes.length > 0 && <div className="mt-3 overflow-x-auto"><table className="w-full text-left text-xs"><caption className="text-left font-semibold mb-2">Verified class frequencies</caption><thead><tr><th scope="col">Class</th><th scope="col">Records</th></tr></thead><tbody>{finding.classes.map((c) => <tr key={c.alias}><td className="py-1 pr-3 break-words">{c.name}</td><td>{c.count}</td></tr>)}</tbody></table></div>}
          {finding.columns.length > 0 && <div className="mt-3 overflow-x-auto"><table className="w-full text-left text-xs"><caption className="text-left font-semibold mb-2">Verified missing values by column</caption><thead><tr><th scope="col">Column</th><th scope="col">Role</th><th scope="col">Missing cells</th></tr></thead><tbody>{finding.columns.map((c) => <tr key={c.name}><td className="py-1 pr-3 break-words">{c.name}</td><td className="pr-3">{c.role}</td><td>{c.count}</td></tr>)}</tbody></table></div>}
          {narrative && <div className="mt-3 space-y-2"><h5 className="font-semibold">What happened</h5>{"\n"}<p className="leading-relaxed">{narrative.summary}</p>
            {cleanLines(narrative.dataset_impact).length > 0 && <><h5 className="font-semibold">Dataset Impact</h5>{"\n"}<Lines values={narrative.dataset_impact} /></>}
          </div>}
          <details className="mt-4 border-t border-border pt-3"><summary className="cursor-pointer text-xs text-muted-foreground">View Technical Evidence</summary>{"\n"}
            <p className="mt-2 text-xs leading-relaxed">Detection method: {finding.method}</p>
            {narrative && <Lines values={narrative.evidence_explanation} />}
          </details>
        </details>;
      })}
    </section>
    {EXPLANATION_SECTIONS.filter(([key]) => key !== "dataset_impact").map(([key, title]) => {
      const groups = sectionGroups(result, key);
      return groups.length ? <section key={key}><h4 className="font-semibold text-base">{title}</h4>{"\n"}
        {groups.map((g, i) => <div key={i} className="mt-3">{g.title && <h5 className="text-xs font-semibold text-muted-foreground">{g.title}</h5>}{"\n"}<Lines values={g.lines} /></div>)}
      </section> : null;
    })}
    <section><h4 className="font-semibold text-base">Analysis Limitations</h4>{"\n"}<Lines values={[...limitations, "Possible causes are hypotheses. Review recommendations before changing records."]} /></section>
  </div>;
}

export function AIInsights({ datasetId, category, revision = "" }: { datasetId: string; category: AICategory; revision?: string }) {
  // Identity-keyed children reset language, results and pending work on dataset/category switches.
  return <InsightsPanel key={`${datasetId}:${category}:${revision}`} datasetId={datasetId} category={category} />;
}

function InsightsPanel({ datasetId, category }: { datasetId: string; category: AICategory }) {
  const [open, setOpen] = useState(false);
  const [language, setLanguage] = useState<AILanguage>("English");
  const [result, setResult] = useState<AIInsight | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  const [configuration, setConfiguration] = useState<AIStatus | null>(null);
  const [statusError, setStatusError] = useState("");
  const generation = useRef(0);
  const request = useRef<AbortController | null>(null);
  const pendingLanguage = useRef<AILanguage | null>(null);
  const saved = useRef(new Map<AILanguage, AIInsight>());

  // Install cleanup before the panel can be clicked; StrictMode replays passive effects later.
  useLayoutEffect(() => () => { generation.current++; request.current?.abort(); }, []);

  function cancel() {
    generation.current++;
    request.current?.abort();
    request.current = null;
    pendingLanguage.current = null;
    setLoading(false);
  }

  async function load(nextLanguage: AILanguage, retry = false) {
    if (request.current && pendingLanguage.current === nextLanguage) return;
    cancel();
    const current = generation.current;
    setLanguage(nextLanguage);
    setOpen(true);
    setError("");
    setCopied(false);
    const cached = saved.current.get(nextLanguage);
    if (cached && currentFormat(cached) && !retry) { setResult({ ...cached, cached: true }); return; }
    setResult(null);
    setLoading(true);
    const controller = new AbortController();
    request.current = controller;
    pendingLanguage.current = nextLanguage;
    setStatusError("");
    void getAIStatus(controller.signal).then((status) => {
      if (generation.current === current) setConfiguration(status);
    }).catch(() => {
      if (generation.current === current) setStatusError("AI configuration status unavailable.");
    });
    // Backend caps its total request budget at ninety seconds, including retries.
    const deadline = window.setTimeout(() => controller.abort(), 95_000);
    try {
      const value = await requestAIInsight(datasetId, category, nextLanguage, controller.signal, retry);
      if (generation.current !== current) return;
      if (value.dataset_id !== datasetId || value.issue_type !== category || value.language !== nextLanguage) {
        throw new Error("AI response did not match this dataset or language. Retry is available.");
      }
      if (!currentFormat(value)) {
        throw new Error("The saved explanation uses an older format. Restart the backend and retry to generate the updated explanation.");
      }
      if (value.source === "gemini") saved.current.set(nextLanguage, value);
      setResult(value);
    } catch (reason) {
      if (generation.current !== current) return;
      setError(controller.signal.aborted ? "AI request timed out. Retry is available." :
        reason instanceof Error ? reason.message : "AI request failed. Retry is available.");
    } finally {
      window.clearTimeout(deadline);
      if (generation.current === current) { request.current = null; pendingLanguage.current = null; setLoading(false); }
    }
  }

  async function copy() {
    if (!currentFormat(result)) return;
    const current = generation.current;
    const text = formatAIExplanation(result);
    try {
      await navigator.clipboard.writeText(text);
      if (generation.current === current) setCopied(true);
    } catch {
      if (generation.current === current) setError("Copy failed. Select the explanation text to copy it manually.");
    }
  }

  return <div className="space-y-3" data-ai-category={category}>
    {!open && <button type="button" aria-label={category === "summary" ? "Generate AI Summary" : `Explain ${category.replaceAll("_", " ")} with AI`} className={buttonClass} onClick={() => void load(language)}>
      <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
      {category === "summary" ? "Generate AI Summary" : category === "class_balance" ? "Explain class balance with AI" : category === "multilingual" ? "Explain multilingual variations with AI" : "Explain with AI"}
    </button>}
    {open && <section aria-label="Mr.clean AI Insights" className="rounded-xl border border-primary/30 bg-background/70 p-4 space-y-4 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="inline-flex items-center gap-2 font-semibold text-primary"><Sparkles className="h-4 w-4" />Mr.clean AI Insights</h3>
        <div className="flex items-center gap-2">
          <label className="text-xs text-muted-foreground">Language <select aria-label="Explanation language"
            value={language} onChange={(e) => void load(e.target.value as AILanguage)}
            className="rounded-md border border-border bg-card px-2 py-1 text-foreground">
            {["English", "Tamil", "Tanglish"].map((v) => <option key={v}>{v}</option>)}
          </select></label>
          <button type="button" aria-label="Close AI Insights" className={buttonClass} onClick={() => { cancel(); setOpen(false); }}><X className="h-3.5 w-3.5" /></button>
        </div>
      </div>
      <p className="text-xs text-muted-foreground">AI interprets saved checks. Your analysis, records and review decisions stay unchanged.</p>
      {configuration && <p className="text-xs text-muted-foreground">{configuration.enabled && configuration.configured ? "AI configured (configuration only)" : "Rule-based mode"} · {configuration.model}</p>}
      {statusError && <p className="text-xs text-amber-300">{statusError}</p>}
      {loading && <div role="status" aria-live="polite" className="space-y-2"><p>Generating explanation…</p>
        <div className="h-3 rounded bg-secondary animate-pulse" /><div className="h-3 w-3/4 rounded bg-secondary animate-pulse" />
      </div>}
      {error && <p role="alert" className="text-red-300 break-words">{error}</p>}
      {result && !currentFormat(result) && <p role="status">The explanation format has changed. Reload the saved explanation to refresh it.</p>}
      {currentFormat(result) && <div className="space-y-3" lang={language === "Tamil" ? "ta" : language === "Tanglish" ? "ta-Latn" : "en"}>
        <p className="text-xs text-cyan">{result.source === "gemini" ? `Generated by Gemini · ${result.model}` : "Rule-based guidance"}{result.cached ? " · Cached" : ""}</p>
        {result.notice && <p role="status" className="text-xs text-amber-300">{result.notice}</p>}
        {result.error_category && <p className="text-xs text-muted-foreground">AI guidance is unavailable or the response did not pass verification. Retry available.</p>}
        <h4 className="font-semibold">{result.explanation.title}</h4>
        <InsightContent result={result} />
        <div className="flex flex-wrap gap-2"><button type="button" className={buttonClass} onClick={() => void copy()}><Copy className="h-3 w-3" />{copied ? "Copied" : "Copy explanation"}</button>
          <a className={buttonClass} href={aiReportUrl(datasetId, language, category)}>Download report with available insights</a></div>
      </div>}
      {!loading && <button type="button" className={buttonClass} onClick={() => void load(language, true)}><RotateCcw className="h-3 w-3" />{result?.source === "gemini" ? "Reload saved explanation" : "Retry"}</button>}
    </section>}
  </div>;
}
