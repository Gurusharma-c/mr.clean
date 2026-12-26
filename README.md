<div align="center">

# Mr.clean

**Explainable Multilingual Dataset Quality Analysis & Cleaning**

*Your Data. Cleaner. Smarter. Reliable.*

Algorithm-driven data validation, Gemini-powered explanations and human-guided cleaning for Tamil, Tanglish and English datasets.

![Python](https://img.shields.io/badge/Python-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?style=flat-square&logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini_AI-4285F4?style=flat-square&logo=googlegemini&logoColor=white)
![DSA](https://img.shields.io/badge/DSA-FF814D?style=flat-square)
![Languages](https://img.shields.io/badge/Languages-Tamil%20%7C%20Tanglish%20%7C%20English-38BDF8?style=flat-square)

[Features](#features) · [Screenshots](#screenshots) · [Architecture](#architecture) · [Algorithms](#algorithms-and-complexity) · [Local Setup](#local-setup) · [Results](#demonstration-results)

</div>

---

![Mr.clean welcome page and interactive sample dataset preview](docs/screenshots/welcome-dashboard.webp)

*Welcome screen with illustrative sample data. Real dataset results appear in the analysis dashboard below.*

## Overview

Mr.clean is a full-stack academic project for assessing the quality of text and tabular datasets before machine learning training. It helps students, data scientists and NLP engineers detect quality issues, understand the evidence behind them, and review corrective actions before exporting a cleaned dataset.

Multilingual text introduces challenges such as Unicode normalization, transliteration, spelling variation and inconsistent labels. Mr.clean combines data structures and string similarity algorithms with optional semantic matching. Google Gemini interprets verified findings and turns them into practical explanations and preventive recommendations.

**Core principle:** algorithms detect issues, AI explains possible causes and impacts, and the user decides how the data should be corrected.

## Features

| Capability | Description |
| --- | --- |
| Dataset ingestion | Upload CSV, TSV, JSON, JSONL or XLSX files, with a documented 20 MB upload limit. |
| Exact duplicate detection | Groups records using normalized text hashing. |
| Near-duplicate detection | Identifies candidate matches through character trigrams, transliteration and bounded edit distance. |
| MinHash | Optional approximate candidate filtering for larger datasets. |
| Semantic matching | Optional embedding-based comparison for meaning-related text. |
| Missing-value detection | Detects blank fields, empty parsed lists and other missing-value representations. |
| Cross-split leakage detection | Flags related text appearing across selected dataset splits. |
| Label conflicts | Identifies conflicting labels within matching text groups. |
| Class balance | Displays class frequencies and flags imbalance. |
| Formatting checks | Detects repeated whitespace and Unicode NFC inconsistencies. |
| Gemini AI Insights | Explains possible causes, ML impact, corrective actions, preventive measures and verification steps. |
| Human review | Lets users inspect flagged records and apply explicit cleaning decisions while preserving the original dataset. |
| Reporting and evaluation | Provides CSV/PDF reports, audit logs, cleaned dataset export and split-dependent model impact and dataset comparison workflows. |

## Screenshots

### Platform overview

The welcome dashboard introduces the quality checks, multilingual matching and human-guided cleaning capabilities.

![Mr.clean feature cards](docs/screenshots/landing-features.webp)

### How it works

Six steps guide the user from raw dataset upload to reviewed data and reports.

![Six-step dataset analysis and cleaning workflow](docs/screenshots/six-step-workflow.webp)

### Supported formats and languages

The capabilities section summarizes supported file formats, languages, optional semantic matching and audit-ready exports.

![Supported formats, Tamil Tanglish and English, and platform capabilities](docs/screenshots/supported-capabilities.webp)

### Diagnostic summary

Configure the selected text, label and optional split columns, then view the analysis results.

![Mr.clean upload configuration and diagnostic summary showing 597 records](docs/screenshots/diagnostic-summary.webp)

### Issue explorer

Inspect categories including duplicates, missing values, label conflicts, formatting and leakage.

![Issue explorer with grid view and issue counts](docs/screenshots/issue-overview.webp)

### AI insights and class distribution

Request AI explanations and review label frequencies and script distribution.

![AI summary controls, prioritized guidance and multilingual class distribution](docs/screenshots/ai-insights-class-balance.webp)

### Human review and exports

Apply decisions, download reports and access evaluation or version comparison when available.

![Human-in-the-loop export controls and evaluation panel](docs/screenshots/review-and-export.webp)

*The four diagnostic, issue explorer, AI insights and export screenshots are from an actual local analysis of the Tamil–Tanglish dataset. The welcome-page preview uses illustrative sample data. Split-dependent controls are disabled in the real run because a split column was not selected.*

## Architecture

```mermaid
flowchart TD
    U["User uploads dataset"] --> F["React + TypeScript"]
    F --> A["FastAPI backend"]
    A --> V["Validation and normalization"]
    V --> D["DSA analysis engine"]
    D --> S["Results and dataset storage"]
    S --> R["Diagnostic dashboard"]
    R --> H["Human review"]
    H --> X["Cleaned dataset and reports"]
    R --> I["AI Insights"]
    I --> G["Gemini API"]
    I --> B["Rule-based fallback"]
    G --> E["Explanations and precautions"]
    B --> E
```

The core analysis is designed to complete independently of Gemini. The frontend displays deterministic findings first, and AI explanations can be requested separately. Saved results and human decisions support reproducible review and reporting.

## Algorithms and complexity

The system combines exact detection with progressively more expensive similarity checks. Complexity below describes the underlying algorithms, rather than a measured end-to-end runtime guarantee.

| Task | Algorithm / data structure | Time complexity |
| --- | --- | --- |
| Missing cells | Linear traversal | O(nc) |
| Exact duplicate groups | Hash map | O(T) expected, including hashing text |
| Class frequencies | Hash map | O(n) expected, plus label processing |
| Character trigrams | Sliding window and sets | O(T) to extract |
| Jaccard-style trigram comparison | Set intersection and union | O(a + b) expected per candidate |
| MinHash signatures | Approximate set similarity | O(kG) for straightforward k-hash signatures |
| Standard edit distance | Dynamic programming | O(pq) per pair |
| Banded edit distance | Bounded dynamic programming | O(w × max(p, q)) per pair, for band width w |
| Exact cross-split matching | Hash-based grouping | O(T) expected, plus reported matches |

**Notation:** n = rows, c = columns, T = total input text length, a and b = trigram set sizes, G = total number of shingles processed, k = number of hash functions, p and q = text lengths, w = band width. Candidate-pair generation and result grouping contribute additional work. Approximate matching can miss candidates, and exhaustive pair comparisons can be quadratic in row count.

### Multilingual text handling

| Representation | Example |
| --- | --- |
| Tamil | வணக்கம், எப்படி இருக்கிறீர்கள்? |
| Tanglish | Vanakkam, eppadi irukeenga? |
| English | Hello, how are you? |

These illustrate equivalent greetings across representations. Similarity is a review signal; script detection alone cannot establish language identity or semantic equivalence.

## Gemini AI Insights

The LLM uses evidence from the analysis engine to provide:

- A dataset-level executive summary and prioritized findings.
- Possible root causes and supporting technical evidence.
- Dataset and machine learning impact.
- Corrective actions and future precautions.
- A verification checklist and analysis limitations.
- Explanations in English, Tamil or Tanglish.
- Rule-based guidance when the AI service is unavailable.

For example, when a selected lyric column contains 21 empty lists, AI Insights can explain that extraction failures or missing source content may have contributed to the issue. It can recommend retrieving the original text, validating parsed lists at ingestion and monitoring missingness by column. Actual causes require investigation.

The backend retains authority over issue counts and metrics. The Gemini API key stays in backend configuration. Explanations use minimized analysis evidence, and the application can continue performing algorithmic checks without LLM access.

## Technology stack

| Layer | Technologies |
| --- | --- |
| Frontend | React, TypeScript, Vite, Tailwind CSS |
| Backend | Python, FastAPI, Uvicorn |
| Data access | SQLAlchemy, SQLite for local development |
| Analysis | Python data structures, Unicode normalization, string similarity, MinHash |
| Optional semantic analysis | Sentence Transformers |
| AI explanations | Google Gemini API |
| Reports | CSV, JSON audit logs, PDF |

## Local setup

Mr.clean is intended to run locally for this academic demonstration. A public deployment is not required.

### Prerequisites

- Python and Node.js compatible with the repository's dependency manifests
- npm and Git
- A Gemini API key for AI-generated explanations (optional for core analysis)

### 1. Clone the repository

```powershell
git clone https://github.com/Gurusharma-c/mr.clean.git
cd mr.clean
```

### 2. Set up Python

From the project root in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Follow any additional setup or version requirements in the checked-in dependency files.

### 3. Configure Gemini

Create a local `backend/.env` file using the repository's environment example and the supported settings. For an existing local installation, keep the working configuration.

```dotenv
GEMINI_API_KEY=YOUR_GEMINI_API_KEY
```

Use the current model and optional LLM settings supported by the backend configuration. Obtain your own key from [Google AI Studio](https://aistudio.google.com/apikey). Never commit a real key, publish the `.env` file or expose secrets in the frontend.

### 4. Start the backend

In the first terminal, from the repository root:

```powershell
cd backend
..\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

- Backend: [http://127.0.0.1:8000](http://127.0.0.1:8000)
- Health check: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)
- API docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs), if enabled

### 5. Start the frontend

Open a second terminal from the repository root:

```powershell
cd frontend
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173) in your browser. Keep both services running.

## Usage

1. Upload a supported dataset.
2. Select the text and label columns. Select a split column if train/test split information exists.
3. Enable MinHash or semantic matching if appropriate.
4. Click **Analyze Dataset** and wait for the diagnostic dashboard.
5. Review grouped findings and their technical evidence.
6. Generate an AI summary or issue-specific explanation and examine suggested precautions.
7. Apply reviewed cleaning decisions.
8. Download the cleaned dataset, issue report, audit log or quality report.

## Demonstration results

A local run on `tamengl.csv` demonstrates multilingual dataset validation. The file contains 597 records, seven columns and mood labels. The selected text column was `Tanglishlyrics`, the label column was `Mood`, and MinHash and semantic matching were disabled.

| Metric | Observed result |
| --- | ---: |
| Total records | 597 |
| Analysis time shown by the application | 12.5 s |
| Exact duplicate groups | 1 |
| Exact duplicate records | 2 (0.34%) |
| Additional near-duplicate pairs | 0 |
| Missing cells across all columns | 43 |
| Rows with missing values | 22 (3.69%) |
| Missing selected-text records | 21 |
| Label conflicts detected | 0 |
| Formatting issues in selected text | 176 (29.48%) |
| Unique rows requiring review under current criteria | 24 |
| Non-empty selected text records | 576 |
| Mood classes | 8 |
| Largest-to-smallest class ratio | 49.4:1 |
| Cross-split leakage | Not evaluated |
| Semantic similarity | Not evaluated |

The 12.5-second figure is one observed local run, with hardware details and repeated trials unavailable. The results demonstrate the configured checks on this dataset and do not establish universal detection accuracy. Formatting-only issues are tracked separately from the main review count; similar records include the existing duplicate group.

## Project structure

The main directories are organized by responsibility:

```text
mr.clean/
├── backend/
│   ├── app/                 # FastAPI services and routes
│   ├── storage/             # Local runtime data (ignored)
│   └── tests/
├── core/
│   └── mrclean/              # Reusable dataset-analysis logic
├── frontend/
│   ├── src/                 # React application
│   └── tests/
├── docs/
│   └── screenshots/         # README screenshots
├── requirements.txt
└── README.md
```

## Testing and evaluation

The project includes core, backend and frontend regression tests, with coverage of multilingual normalization, detection logic, analysis synchronization, error handling and exports. The final checks should include the repository's test commands, TypeScript checks and a frontend production build:

```powershell
cd frontend
npm run build
```

Useful academic evaluation includes comparison against an exhaustive reference, candidate-pair counts, execution time on increasing dataset sizes and precision/recall on manually labelled benchmark datasets.

## Limitations and responsible use

- Leakage checks require appropriate split information and cover the supported overlap patterns.
- Similar texts may convey different meanings and require human review.
- Semantic matching, when enabled, depends on the selected model and may require additional resources.
- AI explanations describe possible causes. Evidence alone cannot establish the exact collection or preprocessing failure.
- Dataset cleaning can change class distributions; verify decisions and use training-only transformations to avoid evaluation bias.
- Local runtime files, API credentials and private datasets should remain outside version control.

## Project information

Mr.clean was developed as an academic project exploring practical applications of data structures, algorithms, natural language processing and explainable AI in dataset preparation.

Repository: [Gurusharma-c/mr.clean](https://github.com/Gurusharma-c/mr.clean)

---

<div align="center">

**Mr.clean · Analyze. Understand. Clean.**

</div>
