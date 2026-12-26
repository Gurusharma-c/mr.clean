# Mr.clean

Mr.clean is a multilingual dataset-quality analysis and human-review platform for Tamil, Tanglish and English. It uses React, TypeScript and Vite for the dashboard, FastAPI and SQLAlchemy for the API, and local DSA-based matching for analysis.

## Features

- Upload CSV, TSV, JSON, JSONL or XLSX files up to 20 MiB.
- Inspect actual headers and select text, label and optional split columns.
- Detect missing values, normalized exact duplicates, label conflicts and formatting issues.
- Find similarity candidates using trigram indexing, safe rejection bounds and banded Levenshtein distance.
- Enable approximate MinHash/LSH or optional semantic matching when needed.
- Review records, keep/remove/relabel them, and create versioned clean CSVs with audit history.
- Inspect split leakage, download leak-free exports, compare versions and run split-based impact checks.

Matches are review candidates. Tamil/Tanglish transliteration is rule-based and can conflate different words. Semantic matching is a separate, opt-in feature.

## Project structure

```text
mr-clean/
├── frontend/          React dashboard, Vite configuration and frontend tests
├── backend/
│   ├── app/           FastAPI routes, database access and legacy static interface
│   ├── tests/         Isolated API and integration tests
│   └── storage/       Local uploads, SQLite default database and export snapshots
├── core/
│   ├── mrclean/       Parsing, normalization, matching, review and publication
│   └── tests/         Core regression tests
├── data/
│   ├── samples/       Small demonstration datasets
│   └── benchmark/     Evaluation pairs and annotation guidance
├── requirements.txt   Python dependencies
└── output/            Generated CLI output and local verification evidence
```

## Setup

Python 3.11 or newer is required for the AI request timeout scope. The recorded verification used Python 3.13 and Node.js 26.14.0 on Windows. Other runtime combinations have not been verified here.

The following commands use PowerShell. Start in the repository root, where this README is located:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

Push-Location frontend
npm.cmd ci
Pop-Location
```

If dependencies are already installed in another Python environment, use that interpreter instead of the example `.venv` path. The full Python requirements include the optional semantic packages; model weights are downloaded separately when semantic matching is first used.

## Configuration

The API reads `backend/.env`. Existing process environment variables take precedence. Do not overwrite an existing configuration or commit credentials.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL/SQLite connection URL. When absent from both the environment and `backend/.env`, the API uses `backend/storage/mrclean.db`. |
| `GEMINI_API_KEY` | Backend-only optional Gemini key. Legacy `LLM_API_KEY` is also supported. |
| `GEMINI_MODEL` | Default `gemini-3.1-flash-lite`. Legacy `LLM_MODEL` is also supported; explicit configured models take precedence over the default. |
| `LLM_ENABLED` | `true` by default; `false` disables provider calls and uses rule-based guidance. |
| `LLM_TIMEOUT_SECONDS` | Total AI request budget, including retries; default 30 seconds, capped at 90. |
| `EMBED_MODEL` | Optional sentence-transformers model override. |
| `VITE_API_TARGET` | Vite proxy target; defaults to `http://127.0.0.1:8000`. Set it in the frontend terminal before starting Vite. |

The root `.env.example` includes a placeholder PostgreSQL URL. Copying it unchanged selects PostgreSQL rather than the SQLite fallback. Supply a valid development connection string if using PostgreSQL.

The `GEMINI_*` names take precedence over their legacy `LLM_*` aliases. The API loads `backend/.env` using an absolute path, whether started from the root or backend directory, and preserves existing process environment variables. Keep keys exclusively in that ignored backend file; never use a `VITE_` variable for credentials. Only allowlisted aggregate counts and fixed detection metadata go to Gemini, after an explicit button click. Raw rows, lyrics, column names, label names and record identifiers are excluded. Normal DSA analysis never calls Gemini.

## Mr.clean AI Insights

After analysis completes, select an issue category and click **Explain with AI**, or use **Generate AI Summary** in Recommendations. Class-balance and multilingual guidance buttons are also available there. The expandable panel offers English, Tamil and Tanglish, possible causes, detection evidence, ML impact, corrective actions, precautions, verification, copy and retry. Only the panel waits; upload, review and analysis state stay independent.

The panel has eight separated sections and expandable issue cards. Each card shows the saved check's status, relevant counts/percentage, and priority only for an actual finding. A clear evaluated check says **No issues detected**; an unperformed check says **Not evaluated**. Detailed algorithm evidence stays under **View Technical Evidence**. The Copy button formats the complete explanation from its structured response, including collapsed issue narratives, without reading dashboard text or copying raw JSON.

Similarity review distinguishes existing exact groups from additional near-duplicate pairs and explicitly identifies disabled semantic checks. Missing-value details separate cells, affected rows, selected text, metadata and verified empty serialized lists; only cells already flagged by DSA are inspected. Class names/frequencies and the largest-to-smallest ratio are shown locally. Safe column/class names replace anonymous provider aliases after validation; raw names, lyrics and records are never sent to Gemini. Detection prose is authored by the backend, so model-written detection numbers are discarded rather than trusted.

`Generated by Gemini` means a real validated provider response. `Rule-based guidance` is a deterministic fallback, including when credentials are missing, disabled, rejected, timed out, rate-limited or the response fails validation. Configuration alone does not establish connectivity. Verified counts and detection methods are attached by the backend and displayed separately; generated prose cannot change analysis or review decisions. Natural-language guidance still requires human review.

AI routes:

- `GET /api/ai/status`: safe configuration and timestamp of the last successful validated request; makes no provider call.
- `POST /api/ai/explain`: `{ "dataset_id": "<id>", "issue_type": "missing_values", "language": "English" }`.
- `POST /api/ai/summary`: `{ "dataset_id": "<id>", "language": "English" }`.
- `GET /datasets/<id>/ai-report?language=Tamil`: downloads the existing health content plus available validated cached insights. It makes no provider calls and does not overwrite original PDFs or export versions.

Supported issue types: `duplicates`, `similar`, `missing_values`, `leakage`, `label_conflicts`, `class_balance`, `formatting`, `multilingual`, `summary`. Additional client-supplied statistics are rejected. The legacy row Explain route keeps its response contract but now uses aggregate summary guidance instead of sending raw rows.

Responses are cached per dataset, analysis/settings revision, category, evidence, language, model, prompt version and response-schema version. Older generic formats are rejected; restart the backend after updating and use Reload saved explanation. Successful responses live for one hour; fallback responses for fifteen seconds. Explicit Retry can retry a fallback immediately but reuses successful responses. The cache holds at most 128 entries; concurrent identical requests share one task. Each worker allows ten new AI operations per minute and four concurrent operations. Transient network/provider failures get at most three attempts with exponential backoff inside the total timeout; authentication and quota failures are not retried. Cache and rate limits are process-local and reset on restart; use shared storage before multi-worker deployment.

For an explicit operator-only live check, run from the project root after activating the Python environment:

```powershell
$env:PYTHONPATH = "core;backend"
python -B -m app.ai_diagnostic
```

This command reads the existing backend configuration, checks model metadata and sends tiny synthetic aggregate requests in each language. It accesses no application database. Its output distinguishes model availability, validated generation, cache hits and safe error categories; it never prints credentials. There is no publicly exposed diagnostic endpoint. A dashboard load never makes a paid connectivity check.

AI reports use bundled OFL-licensed Noto Sans and Noto Sans Tamil fonts with ReportLab and HarfBuzz shaping. The original report remains downloadable separately. AI cache is temporary: download the report while the desired insights are available. The application still has no authentication or dataset ownership layer; knowing an existing dataset ID permits access under the existing local-use API. Do not expose it publicly without authentication and ownership enforcement.

## Run locally

Keep both servers running in separate terminals.

**Terminal 1 — API**, from the repository root:

```powershell
$env:PYTHONPATH="core"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

**Terminal 2 — React dashboard**, from the repository root:

```powershell
cd frontend
npm.cmd run dev -- --port 5173 --strictPort
```

- React dashboard: http://localhost:5173
- API documentation: http://127.0.0.1:8000/docs
- Legacy static interface: http://127.0.0.1:8000/

Vite proxies API requests to the backend. If port 5173 is already serving this project, use the existing frontend rather than starting another instance.

The API has no authentication or rate limiting and is intended for local use. Normal startup connects to the database configured in `backend/.env`; the verification tests use isolated SQLite instead.

## Analyse and review a dataset

1. Open the React dashboard and enter the workspace.
2. Choose a supported file and wait for its headers.
3. Select the text and label columns. Leave split unselected when the dataset has no split.
4. Choose whether to enable MinHash or semantic matching, then select **Analyze Dataset**.
5. The dashboard loads automatically when analysis finishes.
6. Inspect issue categories and record explicit keep, remove or relabel decisions.
7. Apply decisions to create a clean export, then download its CSV and audit from export history.

An accepted dataset ID is saved per browser tab. Refresh resumes that job without submitting another analysis. **Open** loads a known earlier ID. **Retry** recovers interrupted result loading or column inspection using the selected file.

The status contract is `queued → running → done` or `failed`. The UI displays real backend stages and elapsed time. Reads have 30-second deadlines and up to two retries for transient failures; polling is sequential at approximately 1.5-second intervals. After 15 minutes, monitoring pauses with the ID retained for Retry. That pause does not fail the server job. Upload and export submissions are not automatically retried.

## Analysis rules and metric meanings

Flat Python-style lyric lists are parsed safely for analysis:

```text
['line one', 'line two']
[]
['', '   ', None]
```

Empty lists and lists containing only missing/whitespace values are missing text. None, numeric NaN and blank cells are also missing. Zero and false remain valid. Ordinary textual words such as `None` and `NaN` are preserved by default; the shared missing-value helper supports explicit textual null markers.

Parsing uses a whitelist and literal evaluation, never `eval()`. It accepts flat lists up to 65,536 characters and 4096 scalar elements. Nested, malformed or oversized literals remain ordinary text. Original uploaded values are kept separately for review and export.

Missing text is excluded from duplicate/similarity matching, text-based conflicts, semantic matching, leakage groups and valid-text script counts.

| Metric | Meaning |
|---|---|
| Duplicate rows | All rows belonging to normalized exact-duplicate groups. |
| Duplicate groups | Number of distinct duplicate groups. |
| Redundant rows | Sum of each duplicate group's size minus one. |
| Label conflicts | Unique rows flagged by exact or similar-group label conflicts. |
| Similar records | Unique similarity-review rows; these can overlap exact duplicates. |
| Similar pairs | Reported non-exact/semantic pairs, distinct from group membership. |
| Missing cells | Missing values across all inspected columns. |
| Missing rows | Unique rows with one or more missing cells. |
| Formatting issues | Flagged rows, rather than a count of individual whitespace problems. |
| Needs Review | Unique flagged rows; formatting-only rows are excluded and overlapping categories are counted once. |
| Script distribution | Script counts for non-empty selected text, not language-identification accuracy. |

When no split is selected, leakage is **Not Evaluated**. It is not reported as a checked zero.

### Matching options

The default path caches normalized text, character counts and trigram multiplicities, applies safe length/qgram bounds, and uses bounded banded edit distance. Matching keeps the existing threshold and number/negation safeguards. Leader-based grouping prevents chains from merging unrelated records into one large group.

MinHash/LSH is optional and approximate: it can reduce candidate comparisons and can miss near matches. It is not enabled automatically.

Semantic matching loads the model only when enabled with valid text. Model initialization is cached per API process and embeddings are generated in batches. The default is `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`; its first use requires network access unless weights are cached. Semantic candidates remain for human review.

### Export and restart behavior

Published exports have immutable version IDs and matching CSV, audit and decision-receipt snapshots. The manifest identifies the current published version. Root-level legacy copies are compatibility aliases; use version-specific downloads for historical records.

Only explicit review decisions alter exported rows. Existing source files and completed snapshots are retained. Older saved analyses are not automatically recomputed when analysis rules change.

Completed results and export history survive API restarts. Running jobs are in-process background tasks: browser refresh can resume monitoring, but restarting the API interrupts active execution.

## Tests and frontend checks

From the repository root:

```powershell
$env:PYTHONPATH="core;core/tests;backend"
$testRoot=Join-Path $env:TEMP ("mrclean-tests-"+[guid]::NewGuid().ToString("N"))
.\.venv\Scripts\python.exe -B -m pytest core/tests backend/tests -q -p no:cacheprovider --basetemp $testRoot

node --test frontend/tests/*.test.mjs

Push-Location frontend
npm.cmd run typecheck
npm.cmd run build
Pop-Location
```

Backend tests create temporary SQLite databases/storage and block loading real credentials. Frontend function tests use controlled dependencies. Mounted browser tests require Chromium; Edge/Chrome are detected on Windows, or set `MRCLEAN_TEST_BROWSER` to an executable path.

To include the real browser/API workflow, set these variables before the Node test command. Replace the example dataset path with your local file:

```powershell
$env:MRCLEAN_LIVE_DATASET=(Resolve-Path "C:\path\to\tamengl.csv").Path
$env:MRCLEAN_TEST_PYTHON=(Resolve-Path ".venv\Scripts\python.exe").Path
node --test frontend/tests/*.test.mjs
```

The real workflow starts an isolated FastAPI process and Vite proxy, uses the actual application code/database/storage, and tests refresh recovery, MinHash, reports, reviewed exports and completed-data recovery after restart. Without the dataset variable it is skipped; without a browser the mounted browser checks are skipped.

For a local preview of the production build, run `npm.cmd run preview` from `frontend` and open http://localhost:4173. The API must remain running. A successful build does not establish deployment compatibility.

## Recorded local verification

See [the final repository audit](REPOSITORY_AUDIT.md) for cleanup, credential checks, final regression results and remaining local-deployment limitations.

The final AI presentation verification recorded **236 Python tests**, **96 subtests** and **54 Node test entries** passing. The Node entries include browser suites covering twelve AI-panel scenarios, nine analysis-lifecycle scenarios with mocked HTTP, and two real browser/API workflows using temporary SQLite/storage and a copy of the 597-record dataset. TypeScript, build and Git whitespace checks passed. No existing regression tests were removed or weakened.

The final polish keeps duplicate representatives, distinguishes missing text/labels/metadata and empty lists, qualifies possible causes, and supplies issue-specific preventive measures. Disabled semantic matching displays `Semantic similarity: Not evaluated`; script counts do not establish language identity. Class guidance reports observed frequencies and recommends macro F1, per-class recall and training-only balancing. The dashboard, copied text and PDF share verified findings and preserve the actual response source. A panel's PDF selects its saved explanation through the optional `issue_type` query parameter. English/Tamil PDF rendering and desktop/mobile layouts were inspected; clipboard formatting used mocked browser clipboard access.

Live account/model metadata lookup succeeded for the configured `gemini-3.8-flash`. Structured generation timed out at both the default budget and a process-only 75-second diagnostic budget; successful live Gemini explanations have **not** been verified. English/Tamil/Tanglish fallback rendering and schema-valid mocked provider responses passed. The Vite build retains its existing warning for a main JavaScript chunk above 500 kB. These local checks do not establish public deployment readiness.

Follow-up live verification: a tiny generation request to `gemini-3.8-flash` returned upstream HTTP 504. Using a process-only `gemini-3.1-flash-lite` override and a sixty-second budget, the actual FastAPI explanation endpoint returned HTTP 200 with validated Gemini explanations in English, Tamil and Tanglish; repeated requests hit the cache. English required one explicit retry after the numerical-claim guard rejected a response. These tests used synthetic aggregate evidence and temporary SQLite/storage, not user datasets. The existing `.env` remains unchanged.

The updated issue-specific schema also passed live verification on aggregate evidence from an isolated tamengl.csv copy: an English summary containing four detected-issue narratives, plus Tamil and Tanglish missing-value explanations, all returned HTTP 200 with source `gemini` and cache hits. Provider-facing nested grammar bounds are simplified to avoid Gemini's schema-state limit; local Pydantic bounds and claim validation remain enforced. Desktop/mobile screenshots and a replay of the validated live response were inspected; this replay is not an additional unmocked live-provider browser run.

If the panel shows `AI unavailable (timeout)` with the configured model, stop the backend with Ctrl+C and, **from the backend directory**, run:

```powershell
$env:PYTHONPATH = (Resolve-Path ..\core).Path
$env:GEMINI_MODEL = "gemini-3.1-flash-lite"
$env:LLM_TIMEOUT_SECONDS = "60"
C:\Python313\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then click Retry in AI Insights. These overrides affect this terminal session only and do not alter credentials. Configuration alone is still not proof of successful generation; invalid or unsupported responses continue to use labelled fallback guidance.

For the stored 597-record `tamengl.csv` copy, using Tanglishlyrics/Mood with no split and semantic matching disabled:

| Result | Value |
|---|---:|
| Non-empty selected lyric records | 576 |
| Missing cells | 43: 21 Tamil + 21 Tanglish + 1 Movie |
| Non-empty duplicate groups / member rows | 1 / 2 |
| Label conflicts | 0 |
| Formatting rows | 176 |
| Unique review rows | 24 |
| Leakage | Not Evaluated |

The two similarity-review rows belong to the exact duplicate pair; no additional near/semantic pairs were found at the existing threshold.

Backend-reported times were 8.11 seconds with MinHash off and 7.46 seconds with it on. The dashboard appeared about 0.87–0.92 seconds after completion. Actual banded-DP calls fell from 22,764 to four. These are measurements on the available development hardware, not general runtime or recall guarantees.

All 613 pre-existing storage files, the welcome component and theme CSS retained their hashes. Restart verification preserved both completed test datasets and all 12 historical CSV/audit files.

Detailed local evidence and the read-only benchmark script were generated under `output/ponytail-verification/`. That directory is ignored by Git and may not exist in a fresh checkout. The recorded build has a visible 500.77 kB main-chunk warning.

## Core command-line tools

From the repository root, with the Python environment selected:

```powershell
$env:PYTHONPATH="core"
.\.venv\Scripts\python.exe -m mrclean.pipeline data/samples/sample.csv --text text --label label
.\.venv\Scripts\python.exe -m mrclean.pipeline data/samples/split_sample.csv --text text --label label --split split

.\.venv\Scripts\python.exe -m mrclean.review report data/samples/split_sample.csv --split split --out output/cli-review
# Edit action (keep/remove/relabel) and new_label in output/cli-review/issues_report.csv.
.\.venv\Scripts\python.exe -m mrclean.review apply data/samples/split_sample.csv --out output/cli-review

.\.venv\Scripts\python.exe -m mrclean.evaluate data/benchmark/starter_pairs.csv
```

Keep edited review CSVs as UTF-8. Report creation refuses to overwrite an existing review file; choose a fresh output directory for a new review run.

The 20 starter evaluation pairs are AI-written smoke-test examples, not independent accuracy evidence. Use [the annotation specification](data/benchmark/independent_benchmark_spec.md) and [the independent-pair template](data/benchmark/independent_pairs_template.csv) for human annotation and adjudication.

## Current limits

- Live Supabase/PostgreSQL, real semantic-model inference and production deployment were not exercised by the recorded local verification.
- Active jobs require the API process to stay alive; durable job scheduling is not implemented.
- MinHash and phonetic/transliteration candidates require human review. Worst-case matching workloads can still be expensive.
- Docker manifests start the API/PostgreSQL, not the React dashboard. The Compose file does not configure a named PostgreSQL data volume; production deployment has not been verified.
- Optional AI Insights uses Gemini with aggregate-only evidence; provider availability and response latency depend on the configured account/model. Fallback guidance remains available offline.
