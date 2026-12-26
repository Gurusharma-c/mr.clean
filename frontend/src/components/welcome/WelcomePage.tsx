import { useEffect, useRef, useState } from "react";
import {
  AnimatePresence,
  motion,
  MotionConfig,
  useReducedMotion,
} from "framer-motion";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Copy,
  FileCheck2,
  FileSpreadsheet,
  FileWarning,
  GitCompareArrows,
  Languages,
  Menu,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";

interface WelcomePageProps {
  onOpenWorkspace: () => void;
}

const EASE_OUT = [0.22, 1, 0.36, 1] as const;

type FeatureId =
  | "overview"
  | "duplicates"
  | "near"
  | "leakage"
  | "conflicts"
  | "multilingual"
  | "quality";

interface SampleRow {
  id: number;
  lang: "TA" | "TG" | "EN";
  text: string;
  label: string;
  split: "train" | "test";
  status: string;
  tone: "cyan" | "amber" | "purple" | "red" | "ok";
  related: number[];
  note: string;
}

const SAMPLE_ROWS: SampleRow[] = [
  {
    id: 1,
    lang: "EN",
    text: "Great battery backup and clear audio",
    label: "pos",
    split: "train",
    status: "Exact + Conflict",
    tone: "purple",
    related: [2],
    note: "Matches #2 with opposing label (pos vs neg)",
  },
  {
    id: 2,
    lang: "EN",
    text: "Great battery backup and clear audio",
    label: "neg",
    split: "train",
    status: "Conflict",
    tone: "amber",
    related: [1],
    note: "Exact duplicate of #1; conflicting label",
  },
  {
    id: 3,
    lang: "TA",
    text: "இந்த படம் மிகவும் நன்றாக உள்ளது",
    label: "pos",
    split: "train",
    status: "Near-Dup",
    tone: "cyan",
    related: [4],
    note: "Tamil script matches Tanglish phrasing in #4",
  },
  {
    id: 4,
    lang: "TG",
    text: "intha padam romba nalla irukku",
    label: "pos",
    split: "train",
    status: "Leakage",
    tone: "red",
    related: [3, 5],
    note: "Near-duplicate of test row #5 across splits",
  },
  {
    id: 5,
    lang: "TG",
    text: "intha padam romba nalla iruku",
    label: "pos",
    split: "test",
    status: "Test Leak",
    tone: "red",
    related: [4],
    note: "Test split overlaps with train row #4",
  },
  {
    id: 6,
    lang: "EN",
    text: "Fast delivery [extra spaces]",
    label: "[null]",
    split: "train",
    status: "Missing",
    tone: "amber",
    related: [],
    note: "Missing label cell & whitespace formatting anomaly",
  },
];

const FEATURE_MODES: Array<{
  id: FeatureId;
  label: string;
  heading: string;
  description: string;
  badgeText: string;
  focusIds: number[];
  arcs: Array<{ from: number; to: number; color: string }>;
  metrics: Array<{ label: string; value: string; pct: number; color: string }>;
}> = [
  {
    id: "overview",
    label: "Dataset Overview",
    heading: "Dataset Overview",
    description:
      "Inspect duplicates, cross-split leakage, label conflicts and multilingual noise across sample records.",
    badgeText: "SAMPLE: 6 ROWS · 4 FLAGGED",
    focusIds: [1, 2, 3, 4, 5, 6],
    arcs: [
      { from: 1, to: 2, color: "#FBBF24" },
      { from: 3, to: 4, color: "#38BDF8" },
      { from: 4, to: 5, color: "#F87171" },
    ],
    metrics: [
      { label: "Duplicate Detection", value: "2 pairs", pct: 44, color: "#FBBF24" },
      { label: "Similarity Matching", value: "0.91 score", pct: 78, color: "#38BDF8" },
      { label: "Leakage Analysis", value: "1 cross-split", pct: 64, color: "#F87171" },
      { label: "Data Quality", value: "83% healthy", pct: 83, color: "#4ADE80" },
    ],
  },
  {
    id: "duplicates",
    label: "Duplicate Detection",
    heading: "Exact Duplicate Detection",
    description:
      "Identifies repeated rows byte-for-byte after normalization so training weights never memorize repeated samples.",
    badgeText: "SAMPLE: 1 EXACT PAIR",
    focusIds: [1, 2],
    arcs: [{ from: 1, to: 2, color: "#FBBF24" }],
    metrics: [
      { label: "Duplicate Detection", value: "Rows #1 & #2", pct: 92, color: "#FBBF24" },
      { label: "Similarity Matching", value: "1.00 exact", pct: 100, color: "#38BDF8" },
      { label: "Leakage Analysis", value: "Train only", pct: 20, color: "#F87171" },
      { label: "Data Quality", value: "Action: remove", pct: 68, color: "#4ADE80" },
    ],
  },
  {
    id: "near",
    label: "Near-Duplicate Matching",
    heading: "Near-Duplicate & Transliteration Matching",
    description:
      "Groups look-alike Tamil, Tanglish and English phrasing with one leader per group instead of giant chained clusters.",
    badgeText: "SAMPLE: TANGLISH PAIR",
    focusIds: [3, 4],
    arcs: [{ from: 3, to: 4, color: "#38BDF8" }],
    metrics: [
      { label: "Duplicate Detection", value: "1 near-pair", pct: 58, color: "#FBBF24" },
      { label: "Similarity Matching", value: "0.93 match", pct: 93, color: "#38BDF8" },
      { label: "Leakage Analysis", value: "Linked group", pct: 45, color: "#F87171" },
      { label: "Data Quality", value: "Leader-grouped", pct: 80, color: "#4ADE80" },
    ],
  },
  {
    id: "leakage",
    label: "Leakage Detection",
    heading: "Train / Test Leakage Detection",
    description:
      "Highlights records shared across train and test splits so you can strip train-side leaks before evaluation.",
    badgeText: "SAMPLE: TRAIN ↔ TEST LEAK",
    focusIds: [4, 5],
    arcs: [{ from: 4, to: 5, color: "#F87171" }],
    metrics: [
      { label: "Duplicate Detection", value: "Cross-split", pct: 66, color: "#FBBF24" },
      { label: "Similarity Matching", value: "0.91 overlap", pct: 91, color: "#38BDF8" },
      { label: "Leakage Analysis", value: "Critical risk", pct: 95, color: "#F87171" },
      { label: "Data Quality", value: "Bulk fix ready", pct: 72, color: "#4ADE80" },
    ],
  },
  {
    id: "conflicts",
    label: "Label Conflict Detection",
    heading: "Label Conflict Detection",
    description:
      "Catches identical or near-identical texts annotated with opposing labels (pos vs. neg) for human adjudication.",
    badgeText: "SAMPLE: POS VS NEG",
    focusIds: [1, 2],
    arcs: [{ from: 1, to: 2, color: "#C084FC" }],
    metrics: [
      { label: "Duplicate Detection", value: "Same text", pct: 85, color: "#FBBF24" },
      { label: "Similarity Matching", value: "1.00 overlap", pct: 100, color: "#C084FC" },
      { label: "Leakage Analysis", value: "In train split", pct: 28, color: "#F87171" },
      { label: "Data Quality", value: "Relabel needed", pct: 54, color: "#4ADE80" },
    ],
  },
  {
    id: "multilingual",
    label: "Multilingual Analysis",
    heading: "Tamil, Tanglish & English Analysis",
    description:
      "Tracks script distribution and cross-spelling similarity across Tamil Unicode, Tanglish and English records.",
    badgeText: "SAMPLE: 3 SCRIPTS",
    focusIds: [3, 4, 5, 6],
    arcs: [
      { from: 3, to: 4, color: "#38BDF8" },
      { from: 4, to: 5, color: "#FF814D" },
    ],
    metrics: [
      { label: "Duplicate Detection", value: "Cross-script", pct: 62, color: "#FBBF24" },
      { label: "Similarity Matching", value: "Tamil + Tanglish", pct: 88, color: "#38BDF8" },
      { label: "Leakage Analysis", value: "Split checked", pct: 52, color: "#F87171" },
      { label: "Data Quality", value: "UTF-8 safe", pct: 94, color: "#4ADE80" },
    ],
  },
  {
    id: "quality",
    label: "Data Quality Assessment",
    heading: "Missing Values & Formatting Quality",
    description:
      "Surfaces null labels, malformed whitespace or control artifacts alongside class balance and recommended actions.",
    badgeText: "SAMPLE: 1 MISSING LABEL",
    focusIds: [6, 1],
    arcs: [],
    metrics: [
      { label: "Duplicate Detection", value: "Checked", pct: 40, color: "#FBBF24" },
      { label: "Similarity Matching", value: "Normalized", pct: 70, color: "#38BDF8" },
      { label: "Leakage Analysis", value: "Verified", pct: 35, color: "#F87171" },
      { label: "Data Quality", value: "1 null cell", pct: 62, color: "#FF814D" },
    ],
  },
];

const FEATURE_CARDS = [
  {
    title: "Exact Duplicate Detection",
    description:
      "Detects identical records after normalization so repeated examples do not distort training.",
    why: "Prevents memorized weights and inflated accuracy.",
    icon: Copy,
  },
  {
    title: "Near-Duplicate Matching",
    description:
      "Groups spelling and punctuation variants using leader-based clustering and MinHash.",
    why: "Avoids giant chained clusters while catching variations.",
    icon: GitCompareArrows,
  },
  {
    title: "Train/Test Leakage Detection",
    description:
      "Flags records shared across training and testing splits when split info is provided.",
    why: "Protects benchmark integrity and true generalization.",
    icon: ShieldAlert,
  },
  {
    title: "Label Conflict Detection",
    description:
      "Surfaces identical or similar texts assigned contradictory ground-truth labels.",
    why: "Removes conflicting supervision signals before training.",
    icon: AlertTriangle,
  },
  {
    title: "Multilingual Similarity",
    description:
      "Matches Tamil script, Tanglish transliterations, and English text in one pipeline.",
    why: "Handles real-world code-mixed and transliterated corpora.",
    icon: Languages,
  },
  {
    title: "Data Quality Assessment",
    description:
      "Identifies missing cells, leading/trailing spaces, repeated spaces, and non-NFC Unicode.",
    why: "Catches silent ingestion and formatting bugs early.",
    icon: FileWarning,
  },
  {
    title: "Semantic Matching",
    description:
      "Opt-in multilingual embeddings to surface meaning-level paraphrase candidates.",
    why: "Stays lightweight by default; activates when enabled.",
    icon: Sparkles,
  },
  {
    title: "Human Review and Export",
    description:
      "Approve keep, remove, or relabel decisions and export cleaned CSV, audit JSON, and PDF.",
    why: "Every mutation is human-approved and SHA-256 audited.",
    icon: FileCheck2,
  },
];

const WORKFLOW_STEPS = [
  {
    step: "01",
    title: "Upload your dataset.",
    detail: "Select a CSV, TSV, JSON, JSONL, or XLSX file up to 20 MB.",
  },
  {
    step: "02",
    title: "Configure text, label and split columns.",
    detail: "Map columns and choose optional MinHash or semantic matching.",
  },
  {
    step: "03",
    title: "Run dataset analysis.",
    detail: "Inspect duplicates, similarity, leakage, conflicts, and quality.",
  },
  {
    step: "04",
    title: "Review detected issues.",
    detail: "Explore Issue Overview counts and drill into grouped records.",
  },
  {
    step: "05",
    title: "Apply human-approved decisions.",
    detail: "Keep, remove, or relabel rows with optional LLM explanations.",
  },
  {
    step: "06",
    title: "Export cleaned data and reports.",
    detail: "Download cleaned_dataset.csv, leak-free splits, audit_log.json, and PDF.",
  },
];

const CAPABILITIES = [
  "Exact and near-duplicate detection with leader-based grouping",
  "MinHash similarity matching for larger datasets",
  "Optional semantic matching with multilingual embeddings",
  "Human-in-the-loop review with Keep, Remove, and Relabel actions",
  "Cleaned dataset export with original file preserved untouched",
  "SHA-256 audit reports, PDF quality reports, and model impact checks",
];

function toneBadge(tone: SampleRow["tone"]) {
  switch (tone) {
    case "red":
      return "border-red-400/35 bg-red-500/15 text-red-300";
    case "amber":
      return "border-amber-400/35 bg-amber-500/15 text-amber-300";
    case "purple":
      return "border-purple-400/35 bg-purple-500/15 text-purple-300";
    case "cyan":
      return "border-sky-400/35 bg-sky-500/15 text-sky-300";
    case "ok":
      return "border-emerald-400/35 bg-emerald-500/15 text-emerald-300";
  }
}

export function WelcomePage({ onOpenWorkspace }: WelcomePageProps) {
  const reduceMotion = useReducedMotion();
  const [opened, setOpened] = useState<boolean>(() => Boolean(reduceMotion));
  const [scrolled, setScrolled] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [activeFeature, setActiveFeature] = useState<FeatureId>("overview");
  const [hoveredRow, setHoveredRow] = useState<number | null>(null);

  const rowsWrapRef = useRef<HTMLDivElement | null>(null);
  const rowBtnRefs = useRef<Record<number, HTMLButtonElement | null>>({});
  const [arcPaths, setArcPaths] = useState<Array<{ d: string; color: string }>>([]);

  // Phase A -> B -> C -> D coordinated opening sequence (runs once per load)
  useEffect(() => {
    if (reduceMotion) {
      setOpened(true);
      return;
    }
    const timer = window.setTimeout(() => setOpened(true), 1250);
    return () => window.clearTimeout(timer);
  }, [reduceMotion]);

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const currentMode =
    FEATURE_MODES.find((m) => m.id === activeFeature) ?? FEATURE_MODES[0];

  // Recompute SVG bezier arcs between matching sample rows
  useEffect(() => {
    const computeArcs = () => {
      const wrap = rowsWrapRef.current;
      if (!wrap) return;
      const width = wrap.clientWidth || 420;
      const next: Array<{ d: string; color: string }> = [];
      currentMode.arcs.forEach((arc, idx) => {
        const el1 = rowBtnRefs.current[arc.from];
        const el2 = rowBtnRefs.current[arc.to];
        if (!el1 || !el2) return;
        const y1 = el1.offsetTop + el1.offsetHeight / 2;
        const y2 = el2.offsetTop + el2.offsetHeight / 2;
        const x = width - 108 - idx * 12;
        const ctrl = x - 26 - Math.abs(y2 - y1) * 0.2;
        next.push({
          d: `M ${x} ${y1} C ${ctrl} ${y1}, ${ctrl} ${y2}, ${x} ${y2}`,
          color: arc.color,
        });
      });
      setArcPaths(next);
    };

    computeArcs();
    window.addEventListener("resize", computeArcs);
    return () => window.removeEventListener("resize", computeArcs);
  }, [currentMode, opened]);

  const navLinks = [
    { label: "Features", href: "#features" },
    { label: "How It Works", href: "#how-it-works" },
    { label: "Capabilities", href: "#capabilities" },
    { label: "About", href: "#about" },
  ];

  const activeRowSet =
    hoveredRow !== null
      ? new Set([
          hoveredRow,
          ...(SAMPLE_ROWS.find((r) => r.id === hoveredRow)?.related ?? []),
        ])
      : new Set(currentMode.focusIds);

  const inspectedRow =
    hoveredRow !== null
      ? SAMPLE_ROWS.find((r) => r.id === hoveredRow) ?? null
      : null;

  return (
    <MotionConfig reducedMotion="user">
      <div className="min-h-screen bg-background text-foreground relative isolate overflow-x-clip">
        {/* Phase A-C: Cinematic Dark Opening + Centered Wordmark Reveal -> Nav Handoff */}
        <AnimatePresence>
          {!opened && (
            <motion.div
              key="forge-splash"
              initial={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.55, ease: EASE_OUT }}
              onClick={() => setOpened(true)}
              aria-hidden="true"
              className="fixed inset-0 z-[100] grid cursor-pointer place-items-center bg-[#141414]"
            >
              <div
                className="pointer-events-none absolute size-[65vmin] rounded-full"
                style={{
                  background:
                    "radial-gradient(circle, rgba(255,129,77,0.16) 0%, rgba(255,129,77,0.04) 40%, transparent 70%)",
                }}
              />
              <div className="relative flex flex-col items-center">
                <motion.div
                  layoutId="mrclean-brand-logo"
                  className="flex items-baseline text-5xl font-extrabold tracking-[-0.045em] text-foreground sm:text-7xl"
                >
                  <motion.span
                    initial={{ clipPath: "inset(0 100% 0 0)" }}
                    animate={{ clipPath: "inset(0 0% 0 0)" }}
                    transition={{ duration: 0.68, ease: EASE_OUT }}
                    className="inline-block"
                  >
                    Mr.clean
                  </motion.span>
                  <motion.span
                    initial={{ opacity: 0, scale: 0.4 }}
                    animate={{ opacity: 1, scale: 1 }}
                    transition={{ delay: 0.58, duration: 0.28, ease: EASE_OUT }}
                    className="inline-block text-primary"
                    style={{ textShadow: "0 0 18px rgba(255,129,77,0.85)" }}
                  >
                    .
                  </motion.span>
                </motion.div>
                <motion.p
                  initial={{ opacity: 0, letterSpacing: "0.38em" }}
                  animate={{ opacity: 0.75, letterSpacing: "0.22em" }}
                  transition={{ delay: 0.35, duration: 0.6, ease: EASE_OUT }}
                  className="mt-4 font-mono text-[11px] uppercase text-muted-foreground"
                >
                  Dataset Intelligence Platform
                </motion.p>
              </div>
            </motion.div>
          )}
        </AnimatePresence>

        {/* Subtle Ambient Background Motion (Settled Experience) */}
        <div
          aria-hidden="true"
          className="pointer-events-none fixed inset-0 -z-10 overflow-hidden"
        >
          <motion.div
            animate={
              reduceMotion
                ? undefined
                : { x: [-16, 18, -16], y: [-8, 12, -8] }
            }
            transition={{ duration: 18, repeat: Infinity, ease: "easeInOut" }}
            className="absolute -top-28 -left-24 h-[620px] w-[72vw] max-w-[920px] rotate-[18deg] opacity-75"
            style={{
              background:
                "linear-gradient(125deg, rgba(255,129,77,0.13) 0%, rgba(255,180,120,0.04) 38%, transparent 72%)",
              filter: "blur(36px)",
            }}
          />
          <motion.div
            animate={
              reduceMotion
                ? undefined
                : { x: [14, -18, 14], y: [8, -12, 8] }
            }
            transition={{ duration: 22, repeat: Infinity, ease: "easeInOut" }}
            className="absolute top-12 right-[-8%] h-[420px] w-[42vw] max-w-[520px] opacity-55"
            style={{
              background:
                "radial-gradient(circle, rgba(56,189,248,0.07) 0%, transparent 68%)",
            }}
          />
        </div>

        {/* Navigation Bar */}
        <header
          className={`sticky top-0 z-50 border-b transition-colors duration-300 ${
            scrolled || mobileMenuOpen
              ? "border-white/10 bg-[#141414]/82 backdrop-blur-md"
              : "border-transparent bg-transparent"
          }`}
        >
          <div className="mx-auto flex h-[74px] max-w-7xl items-center justify-between gap-6 px-5 sm:px-8 lg:px-12">
            <a
              href="#top"
              className="flex items-baseline gap-3 rounded-md focus-visible:outline-2 focus-visible:outline-primary"
            >
              {opened ? (
                <motion.span
                  layoutId="mrclean-brand-logo"
                  transition={{ duration: 0.65, ease: EASE_OUT }}
                  className="text-[24px] font-extrabold tracking-[-0.045em] text-foreground"
                >
                  Mr.clean
                  <span
                    className="text-primary"
                    style={{ textShadow: "0 0 12px rgba(255,129,77,0.45)" }}
                  >
                    .
                  </span>
                </motion.span>
              ) : (
                <span className="opacity-0 text-[24px] font-extrabold">
                  Mr.clean.
                </span>
              )}
              <span className="hidden sm:inline-block border-l border-white/15 pl-3 font-mono text-[10.5px] uppercase tracking-[0.16em] text-muted-foreground">
                Dataset Intelligence Platform
              </span>
            </a>

            <nav aria-label="Primary" className="hidden lg:flex items-center gap-8">
              {navLinks.map((link) => (
                <a
                  key={link.label}
                  href={link.href}
                  className="relative py-1.5 text-[14.5px] font-medium text-foreground/75 transition-colors hover:text-foreground after:absolute after:inset-x-0 after:bottom-0 after:h-px after:origin-right after:scale-x-0 after:bg-primary after:transition-transform after:duration-300 hover:after:origin-left hover:after:scale-x-100"
                >
                  {link.label}
                </a>
              ))}
            </nav>

            <div className="flex items-center gap-2.5">
              <button
                type="button"
                onClick={onOpenWorkspace}
                className="inline-flex h-10 items-center gap-2 rounded-xl bg-primary px-4 text-[13.5px] font-semibold text-primary-foreground transition-all hover:bg-[#f26a33] hover:-translate-y-0.5 cursor-pointer"
              >
                <span>Upload Dataset</span>
                <ArrowRight className="h-4 w-4" aria-hidden="true" />
              </button>

              <button
                type="button"
                onClick={() => setMobileMenuOpen((v) => !v)}
                aria-expanded={mobileMenuOpen}
                aria-label={mobileMenuOpen ? "Close menu" : "Open menu"}
                className="grid h-10 w-10 place-items-center rounded-xl border border-white/15 text-foreground lg:hidden cursor-pointer"
              >
                {mobileMenuOpen ? (
                  <X className="h-5 w-5" aria-hidden="true" />
                ) : (
                  <Menu className="h-5 w-5" aria-hidden="true" />
                )}
              </button>
            </div>
          </div>

          <AnimatePresence>
            {mobileMenuOpen && (
              <motion.div
                initial={{ opacity: 0, height: 0 }}
                animate={{ opacity: 1, height: "auto" }}
                exit={{ opacity: 0, height: 0 }}
                transition={{ duration: 0.25, ease: EASE_OUT }}
                className="overflow-hidden border-t border-white/10 bg-[#141414]/95 px-5 py-4 lg:hidden"
              >
                <ul className="grid gap-1">
                  {navLinks.map((link) => (
                    <li key={link.label}>
                      <a
                        href={link.href}
                        onClick={() => setMobileMenuOpen(false)}
                        className="flex min-h-11 items-center rounded-lg px-2 text-[15px] font-medium text-foreground hover:bg-white/5"
                      >
                        {link.label}
                      </a>
                    </li>
                  ))}
                </ul>
              </motion.div>
            )}
          </AnimatePresence>
        </header>

        <main id="top">
          {/* Phase D: Hero Section */}
          <section
            aria-label="Hero"
            className="mx-auto max-w-7xl px-5 pt-10 pb-16 sm:px-8 sm:pt-12 sm:pb-20 lg:px-12 lg:pt-14"
          >
            <div className="grid grid-cols-1 items-center gap-10 lg:grid-cols-[minmax(0,0.78fr)_minmax(0,1.42fr)] lg:gap-10">
              {/* Left Copy */}
              <div className="max-w-[540px]">
                <motion.p
                  initial={{ opacity: 0, y: 12 }}
                  animate={opened ? { opacity: 1, y: 0 } : { opacity: 0, y: 12 }}
                  transition={{ delay: 0.08, duration: 0.55, ease: EASE_OUT }}
                  className="flex items-center gap-3 font-mono text-[11px] uppercase tracking-[0.22em] text-muted-foreground"
                >
                  <span aria-hidden="true" className="h-px w-7 bg-primary" />
                  Dataset Intelligence Platform
                </motion.p>

                <h1 className="mt-6 text-[2.7rem] font-extrabold leading-[0.96] tracking-[-0.045em] text-foreground sm:text-[3.4rem] xl:text-[4.05rem]">
                  <span className="block overflow-hidden pb-1 -mb-1">
                    <motion.span
                      initial={{ y: "106%" }}
                      animate={opened ? { y: "0%" } : { y: "106%" }}
                      transition={{ delay: 0.14, duration: 0.7, ease: EASE_OUT }}
                      className="block"
                    >
                      Your Data.
                    </motion.span>
                  </span>
                  <span className="block overflow-hidden pb-1 -mb-1">
                    <motion.span
                      initial={{ y: "106%" }}
                      animate={opened ? { y: "0%" } : { y: "106%" }}
                      transition={{ delay: 0.26, duration: 0.7, ease: EASE_OUT }}
                      className="block"
                    >
                      Cleaner.{" "}
                      <span className="text-primary">Smarter.</span>
                    </motion.span>
                  </span>
                  <span className="block overflow-hidden pb-1 -mb-1">
                    <motion.span
                      initial={{ y: "106%" }}
                      animate={opened ? { y: "0%" } : { y: "106%" }}
                      transition={{ delay: 0.38, duration: 0.7, ease: EASE_OUT }}
                      className="block text-primary"
                    >
                      Reliable.
                    </motion.span>
                  </span>
                </h1>

                <motion.p
                  initial={{ opacity: 0, y: 14 }}
                  animate={opened ? { opacity: 1, y: 0 } : { opacity: 0, y: 14 }}
                  transition={{ delay: 0.48, duration: 0.6, ease: EASE_OUT }}
                  className="mt-6 max-w-[31rem] text-[16px] leading-[1.62] text-muted-foreground sm:text-[17px]"
                >
                  Find duplicates, detect data leakage, resolve inconsistencies
                  and prepare high-quality datasets for reliable machine
                  learning.
                </motion.p>

                <div className="mt-8 flex flex-wrap items-center gap-3">
                  <motion.button
                    type="button"
                    initial={{ opacity: 0, y: 14 }}
                    animate={
                      opened ? { opacity: 1, y: 0 } : { opacity: 0, y: 14 }
                    }
                    transition={{ delay: 0.56, duration: 0.55, ease: EASE_OUT }}
                    whileHover={{ scale: 1.025, y: -2 }}
                    whileTap={{ scale: 0.985 }}
                    onClick={onOpenWorkspace}
                    className="group inline-flex h-[52px] items-center gap-2.5 rounded-2xl bg-primary px-6 text-[15px] font-semibold text-primary-foreground transition-colors hover:bg-[#f26a33] hover:shadow-[0_14px_30px_-14px_rgba(255,129,77,0.7)] cursor-pointer"
                  >
                    <span>Analyze Your Dataset</span>
                    <ArrowRight
                      className="h-[18px] w-[18px] transition-transform duration-300 group-hover:translate-x-1"
                      aria-hidden="true"
                    />
                  </motion.button>
                  <motion.a
                    href="#features"
                    initial={{ opacity: 0, y: 14 }}
                    animate={
                      opened ? { opacity: 1, y: 0 } : { opacity: 0, y: 14 }
                    }
                    transition={{ delay: 0.64, duration: 0.55, ease: EASE_OUT }}
                    whileHover={{ scale: 1.02, y: -1 }}
                    whileTap={{ scale: 0.985 }}
                    className="inline-flex h-[52px] items-center rounded-2xl border border-white/30 px-6 text-[15px] font-medium text-foreground transition-colors hover:border-foreground hover:bg-foreground hover:text-background"
                  >
                    Explore Features
                  </motion.a>
                </div>

                <motion.p
                  initial={{ opacity: 0 }}
                  animate={opened ? { opacity: 1 } : { opacity: 0 }}
                  transition={{ delay: 0.72, duration: 0.6, ease: EASE_OUT }}
                  className="mt-8 flex items-center gap-2 border-t border-white/10 pt-5 text-[13px] text-muted-foreground"
                >
                  <CheckCircle2
                    className="h-4 w-4 shrink-0 text-primary"
                    aria-hidden="true"
                  />
                  Built for data quality, multilingual matching and ML dataset
                  reliability.
                </motion.p>
              </div>

              {/* Right Side — Interactive Feature Selector + Dataset Workbench */}
              <motion.div
                initial={{ opacity: 0, x: 28, scale: 0.96 }}
                animate={
                  opened
                    ? { opacity: 1, x: 0, scale: 1 }
                    : { opacity: 0, x: 28, scale: 0.96 }
                }
                transition={{ delay: 0.25, duration: 0.78, ease: EASE_OUT }}
                className="space-y-3 min-w-0"
              >
                {/* Interactive 7-Feature Selector */}
                <div className="flex flex-col gap-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[10.5px] uppercase tracking-[0.18em] text-muted-foreground">
                      Interactive Feature Selector
                    </span>
                    <span className="rounded-full border border-sky-400/30 bg-sky-500/10 px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.12em] text-sky-300">
                      ILLUSTRATIVE PREVIEW — SAMPLE DATA
                    </span>
                  </div>

                  <div
                    role="radiogroup"
                    aria-label="Dataset intelligence feature selector"
                    className="flex gap-1 overflow-x-auto rounded-2xl border border-white/10 bg-card p-1 [scrollbar-width:none]"
                  >
                    {FEATURE_MODES.map((mode) => {
                      const active = mode.id === activeFeature;
                      return (
                        <button
                          key={mode.id}
                          type="button"
                          role="radio"
                          aria-checked={active}
                          onClick={() => {
                            setActiveFeature(mode.id);
                            setHoveredRow(null);
                          }}
                          className={`relative shrink-0 rounded-xl px-3 py-2 text-[12px] font-medium whitespace-nowrap transition-colors cursor-pointer ${
                            active
                              ? "text-primary-foreground font-semibold"
                              : "text-muted-foreground hover:text-foreground"
                          }`}
                        >
                          {active && (
                            <motion.span
                              layoutId="wb-feature-pill"
                              transition={{
                                type: "spring",
                                stiffness: 380,
                                damping: 32,
                              }}
                              className="absolute inset-0 rounded-xl bg-primary"
                            />
                          )}
                          <span className="relative">{mode.label}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>

                {/* Stylized Dataset Workbench (Backend Cutting-Mat Frame) */}
                <div className="fg-mat">
                  <div aria-hidden="true" className="fg-ruler-x">
                    <span style={{ left: "0%" }}>0</span>
                    <span style={{ left: "20%" }}>2</span>
                    <span style={{ left: "40%" }}>4</span>
                    <span style={{ left: "60%" }}>6</span>
                    <span style={{ left: "80%" }}>8</span>
                    <span style={{ left: "100%" }}>10</span>
                  </div>
                  <div aria-hidden="true" className="fg-ruler-y">
                    <span style={{ top: "0%" }}>0</span>
                    <span style={{ top: "25%" }}>2.5</span>
                    <span style={{ top: "50%" }}>5</span>
                    <span style={{ top: "75%" }}>7.5</span>
                  </div>
                  <div className="fg-board space-y-3.5">
                    <div className="fg-lamp" aria-hidden="true" />
                    <div className="fg-scanline" aria-hidden="true" />
                    <AnimatePresence mode="wait">
                      <motion.div
                        key={currentMode.id}
                        initial={{ opacity: 0, y: 6 }}
                        animate={{ opacity: 1, y: 0 }}
                        exit={{ opacity: 0, y: -4 }}
                        transition={{ duration: 0.24, ease: EASE_OUT }}
                        className="relative z-[3] flex flex-wrap items-start justify-between gap-3 border-b border-white/8 pb-3"
                      >
                        <div>
                          <h2 className="text-[16px] font-bold text-foreground">
                            {currentMode.heading}
                          </h2>
                          <p className="mt-1 text-[12.5px] text-muted-foreground max-w-xl">
                            {currentMode.description}
                          </p>
                        </div>
                        <span className="inline-flex items-center rounded-full border border-sky-400/35 bg-sky-500/10 px-3 py-1 font-mono text-[10px] uppercase tracking-[0.12em] text-sky-300">
                          {currentMode.badgeText}
                        </span>
                      </motion.div>
                    </AnimatePresence>

                    {/* 65% Table + 35% Sample Diagnostic Mix */}
                    <div className="relative z-[3] grid grid-cols-1 lg:grid-cols-[minmax(0,1.85fr)_minmax(195px,1fr)] gap-3 items-stretch">
                      {/* Left: Sample Dataset Table */}
                      <div className="flex flex-col rounded-xl border border-white/8 bg-[#111110] overflow-hidden">
                        <div className="grid grid-cols-[32px_minmax(0,1fr)_48px_44px_102px] gap-1.5 border-b border-white/8 px-3 py-2 font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
                          <span>ROW</span>
                          <span>TEXT SAMPLE</span>
                          <span>LABEL</span>
                          <span>SPLIT</span>
                          <span>SIGNAL</span>
                        </div>

                        <div ref={rowsWrapRef} className="relative grid flex-1">
                          <svg
                            aria-hidden="true"
                            className="pointer-events-none absolute inset-0 z-[2] h-full w-full"
                          >
                            {arcPaths.map((arc, i) => (
                              <motion.path
                                key={`${currentMode.id}-arc-${i}`}
                                d={arc.d}
                                fill="none"
                                stroke={arc.color}
                                strokeWidth={1.7}
                                strokeDasharray="4 4"
                                initial={{ pathLength: 0, opacity: 0 }}
                                animate={{ pathLength: 1, opacity: 0.82 }}
                                transition={{ duration: 0.55, ease: EASE_OUT }}
                              />
                            ))}
                          </svg>

                          {SAMPLE_ROWS.map((row) => {
                            const lit = activeRowSet.has(row.id);
                            const leftBorder =
                              row.tone === "purple"
                                ? "border-l-purple-400"
                                : row.tone === "amber"
                                  ? "border-l-amber-400"
                                  : row.tone === "cyan"
                                    ? "border-l-sky-400"
                                    : row.tone === "red"
                                      ? "border-l-red-400"
                                      : "border-l-emerald-400";
                            return (
                              <button
                                key={row.id}
                                ref={(el) => {
                                  rowBtnRefs.current[row.id] = el;
                                }}
                                type="button"
                                onMouseEnter={() => setHoveredRow(row.id)}
                                onMouseLeave={() => setHoveredRow(null)}
                                onFocus={() => setHoveredRow(row.id)}
                                onBlur={() => setHoveredRow(null)}
                                className={`relative z-[3] grid grid-cols-[32px_minmax(0,1fr)_48px_44px_102px] items-center gap-1.5 border-b border-l-2 border-white/5 px-3 py-2 text-left transition-all duration-200 last:border-b-0 cursor-pointer ${
                                  lit
                                    ? `${leftBorder} bg-white/[0.045] opacity-100`
                                    : "border-l-transparent opacity-35 hover:opacity-75"
                                }`}
                              >
                                <span className="font-mono text-[11px] text-muted-foreground">
                                  #{row.id}
                                </span>
                                <span className="truncate text-[12px] text-foreground">
                                  <span className="mr-1.5 rounded bg-white/8 px-1 py-0.5 font-mono text-[9px] text-muted-foreground">
                                    {row.lang}
                                  </span>
                                  {row.text}
                                </span>
                                <span
                                  className={`rounded px-1.5 py-0.5 text-center font-mono text-[10.5px] truncate ${
                                    row.label === "[null]"
                                      ? "bg-red-500/15 text-red-300"
                                      : "bg-white/5 text-muted-foreground"
                                  }`}
                                >
                                  {row.label}
                                </span>
                                <span className="rounded bg-white/5 px-1.5 py-0.5 text-center font-mono text-[10.5px] text-muted-foreground truncate">
                                  {row.split}
                                </span>
                                <span
                                  className={`justify-self-start rounded-full border px-2 py-0.5 font-mono text-[9.5px] font-semibold whitespace-nowrap ${toneBadge(
                                    row.tone
                                  )}`}
                                >
                                  {row.status}
                                </span>
                              </button>
                            );
                          })}
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-white/8 bg-[#181716] px-3 py-2 text-[11px]">
                          <span className="text-muted-foreground">
                            {inspectedRow
                              ? `Row #${inspectedRow.id} (${inspectedRow.split}) — ${inspectedRow.note}`
                              : "Hover or focus a sample row to trace links"}
                          </span>
                          <span className="font-medium text-foreground">
                            Illustrative sample only
                          </span>
                        </div>
                      </div>

                      {/* Right: Sample Diagnostic Mix Panel */}
                      <aside
                        aria-label="Sample diagnostic mix"
                        className="flex flex-col justify-between gap-3 rounded-xl border border-white/8 bg-[#111110] p-3.5"
                      >
                        <div className="space-y-3">
                          <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-muted-foreground">
                            SAMPLE DIAGNOSTIC MIX
                          </p>
                          <div className="space-y-2.5">
                            {currentMode.metrics.map((m) => (
                              <div key={m.label} className="space-y-1">
                                <div className="flex items-baseline justify-between gap-2 text-[11.5px]">
                                  <span className="font-medium text-foreground truncate">
                                    {m.label}
                                  </span>
                                  <span className="font-mono text-[11px] text-muted-foreground shrink-0">
                                    {m.value}
                                  </span>
                                </div>
                                <div className="h-1.5 w-full rounded-full bg-white/8 overflow-hidden">
                                  <motion.div
                                    key={`${currentMode.id}-${m.label}`}
                                    initial={{ scaleX: 0 }}
                                    animate={{ scaleX: m.pct / 100 }}
                                    transition={{ duration: 0.55, ease: EASE_OUT }}
                                    className="h-full w-full origin-left rounded-full"
                                    style={{ backgroundColor: m.color }}
                                  />
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>

                        <p className="border-t border-white/8 pt-2.5 text-[10.5px] leading-relaxed text-muted-foreground">
                          Sample metrics shown for UI demonstration.
                          <br />
                          Upload your file below for real analysis.
                        </p>
                      </aside>
                    </div>
                  </div>
                </div>
              </motion.div>
            </div>
          </section>

          {/* Features Section (8 Cards) */}
          <section
            id="features"
            className="border-t border-white/8 py-16 sm:py-20"
          >
            <div className="mx-auto max-w-7xl px-5 sm:px-8 lg:px-12">
              <motion.div
                initial={{ opacity: 0, y: 18 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.2 }}
                transition={{ duration: 0.6, ease: EASE_OUT }}
                className="max-w-2xl"
              >
                <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-primary">
                  Features
                </p>
                <h2 className="mt-2.5 text-3xl font-bold tracking-tight sm:text-4xl">
                  Everything Your Dataset Needs.
                </h2>
                <p className="mt-3 text-[15px] text-muted-foreground">
                  Focused quality diagnostics built to surface silent training
                  risks before you train or evaluate a model.
                </p>
              </motion.div>

              <div className="mt-10 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
                {FEATURE_CARDS.map((feat, idx) => {
                  const Icon = feat.icon;
                  return (
                    <motion.article
                      key={feat.title}
                      initial={{ opacity: 0, y: 20 }}
                      whileInView={{ opacity: 1, y: 0 }}
                      viewport={{ once: true, amount: 0.15 }}
                      transition={{
                        delay: idx * 0.05,
                        duration: 0.5,
                        ease: EASE_OUT,
                      }}
                      whileHover={reduceMotion ? undefined : { y: -4 }}
                      className="flex flex-col rounded-2xl border border-white/10 bg-card p-5 transition-[border-color,box-shadow] duration-250 hover:border-primary/50 hover:shadow-[0_18px_40px_-24px_rgba(255,129,77,0.28)]"
                    >
                      <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-primary/25 bg-primary/12 text-primary">
                        <Icon className="h-5 w-5" aria-hidden="true" />
                      </div>
                      <h3 className="mt-4 text-[16px] font-semibold text-foreground">
                        {feat.title}
                      </h3>
                      <p className="mt-2 text-[13px] leading-relaxed text-muted-foreground">
                        {feat.description}
                      </p>
                      <p className="mt-auto pt-3 border-t border-white/8 text-[11.5px] font-mono text-sky-300">
                        {feat.why}
                      </p>
                    </motion.article>
                  );
                })}
              </div>
            </div>
          </section>

          {/* How It Works (6-Step Connected Timeline) */}
          <section
            id="how-it-works"
            className="border-t border-white/8 py-16 sm:py-20"
          >
            <div className="mx-auto max-w-7xl px-5 sm:px-8 lg:px-12">
              <motion.div
                initial={{ opacity: 0, y: 18 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.2 }}
                transition={{ duration: 0.6, ease: EASE_OUT }}
                className="max-w-2xl"
              >
                <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-primary">
                  How It Works
                </p>
                <h2 className="mt-2.5 text-3xl font-bold tracking-tight sm:text-4xl">
                  Six steps from raw file to verified dataset.
                </h2>
              </motion.div>

              <div className="mt-10 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {WORKFLOW_STEPS.map((item, idx) => (
                  <motion.div
                    key={item.step}
                    initial={{ opacity: 0, y: 20 }}
                    whileInView={{ opacity: 1, y: 0 }}
                    viewport={{ once: true, amount: 0.15 }}
                    transition={{
                      delay: idx * 0.08,
                      duration: 0.52,
                      ease: EASE_OUT,
                    }}
                    className="rounded-2xl border border-white/10 bg-card p-5"
                  >
                    <span className="font-mono text-xs font-bold tracking-[0.16em] text-primary">
                      STEP {item.step}
                    </span>
                    <h3 className="mt-2 text-[15.5px] font-semibold text-foreground">
                      {item.title}
                    </h3>
                    <p className="mt-1.5 text-[13px] leading-relaxed text-muted-foreground">
                      {item.detail}
                    </p>
                  </motion.div>
                ))}
              </div>
            </div>
          </section>

          {/* Capabilities Section */}
          <section
            id="capabilities"
            className="border-t border-white/8 py-16 sm:py-20"
          >
            <div className="mx-auto max-w-7xl px-5 sm:px-8 lg:px-12">
              <div className="grid grid-cols-1 gap-10 lg:grid-cols-[0.9fr_1.1fr] lg:items-start">
                <motion.div
                  initial={{ opacity: 0, y: 18 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true, amount: 0.2 }}
                  transition={{ duration: 0.6, ease: EASE_OUT }}
                  className="space-y-5"
                >
                  <div>
                    <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-sky-300">
                      Capabilities
                    </p>
                    <h2 className="mt-2.5 text-3xl font-bold tracking-tight sm:text-4xl">
                      Supported Formats &amp; Languages.
                    </h2>
                    <p className="mt-3 text-[15px] leading-relaxed text-muted-foreground">
                      Every capability below is backed by the existing Mr.clean
                      ingestion, matching, and export pipeline.
                    </p>
                  </div>

                  <div>
                    <p className="font-mono text-[10.5px] uppercase tracking-wider text-muted-foreground mb-2">
                      Input Formats
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {["CSV", "TSV", "JSON", "JSONL", "XLSX"].map((fmt) => (
                        <span
                          key={fmt}
                          className="inline-flex items-center gap-1.5 rounded-lg border border-white/12 bg-card px-3 py-1.5 font-mono text-xs text-foreground"
                        >
                          <FileSpreadsheet
                            className="h-3.5 w-3.5 text-primary"
                            aria-hidden="true"
                          />
                          {fmt}
                        </span>
                      ))}
                    </div>
                  </div>

                  <div>
                    <p className="font-mono text-[10.5px] uppercase tracking-wider text-muted-foreground mb-2">
                      Language Matching
                    </p>
                    <div className="flex flex-wrap gap-2">
                      {["Tamil", "Tanglish", "English"].map((lang) => (
                        <span
                          key={lang}
                          className="rounded-lg border border-sky-400/25 bg-sky-500/10 px-3 py-1.5 font-mono text-xs text-sky-300"
                        >
                          {lang}
                        </span>
                      ))}
                    </div>
                  </div>
                </motion.div>

                <ul className="grid gap-3">
                  {CAPABILITIES.map((cap, idx) => (
                    <motion.li
                      key={cap}
                      initial={{ opacity: 0, x: 16 }}
                      whileInView={{ opacity: 1, x: 0 }}
                      viewport={{ once: true, amount: 0.15 }}
                      transition={{
                        delay: idx * 0.05,
                        duration: 0.48,
                        ease: EASE_OUT,
                      }}
                      className="flex items-center gap-3 rounded-xl border border-white/10 bg-card px-4 py-3.5 text-sm text-foreground"
                    >
                      <Sparkles
                        className="h-4 w-4 shrink-0 text-primary"
                        aria-hidden="true"
                      />
                      <span>{cap}</span>
                    </motion.li>
                  ))}
                </ul>
              </div>
            </div>
          </section>

          {/* Final CTA Section */}
          <section id="about" className="border-t border-white/8 py-16 sm:py-24">
            <div className="mx-auto max-w-7xl px-5 sm:px-8 lg:px-12">
              <motion.div
                initial={{ opacity: 0, y: 22, scale: 0.985 }}
                whileInView={{ opacity: 1, y: 0, scale: 1 }}
                viewport={{ once: true, amount: 0.2 }}
                transition={{ duration: 0.65, ease: EASE_OUT }}
                className="flex flex-col justify-between gap-8 rounded-[26px] border border-white/14 bg-gradient-to-br from-primary/12 via-card to-sky-500/8 p-8 sm:p-12 lg:flex-row lg:items-center"
              >
                <div className="max-w-xl">
                  <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-primary">
                    Ready to Inspect
                  </p>
                  <h2 className="mt-3 text-3xl font-bold tracking-tight sm:text-4xl">
                    Better Data. Better Machine Learning.
                  </h2>
                  <p className="mt-3 text-[15.5px] leading-relaxed text-muted-foreground">
                    Start inspecting your dataset and discover issues before they
                    affect your models.
                  </p>
                </div>

                <motion.button
                  type="button"
                  whileHover={{ scale: 1.03, y: -2 }}
                  whileTap={{ scale: 0.985 }}
                  onClick={onOpenWorkspace}
                  className="group inline-flex h-[54px] shrink-0 items-center justify-center gap-2.5 rounded-2xl bg-primary px-7 text-[15px] font-semibold text-primary-foreground transition-colors hover:bg-[#f26a33] hover:shadow-[0_14px_30px_-14px_rgba(255,129,77,0.7)] cursor-pointer"
                >
                  <span>Upload Your Dataset</span>
                  <ArrowRight
                    className="h-[18px] w-[18px] transition-transform duration-300 group-hover:translate-x-1"
                    aria-hidden="true"
                  />
                </motion.button>
              </motion.div>
            </div>
          </section>
        </main>

        <footer className="border-t border-white/8 py-8 text-xs text-muted-foreground">
          <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-5 sm:px-8 lg:px-12">
            <span>Mr.clean · Dataset Intelligence Platform</span>
            <span>Tamil · Tanglish · English</span>
          </div>
        </footer>
      </div>
    </MotionConfig>
  );
}
