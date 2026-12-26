# Final repository audit

Completed locally on 26 December 2026. This audit covers the completed application and its accumulated changes since the initial commit. No production credentials, datasets, databases or reports belong in the source delivery.

## Targeted cleanup

- Removed the confirmed unused `json` import from `backend/app/main.py`. Reference search and an AST import-use check found no other unused imports in production Python modules. Strict TypeScript checks include unused locals and parameters. Framework routes, CLI functions, optional integrations and operator diagnostics were retained.
- Expanded `.gitignore` for Vite caches, coverage outputs, TypeScript build metadata, local databases and sidecars, credentials, editor backups and OS artifacts. React source, package lockfile, fonts/licence, sample datasets and all regression tests remain deliverable.
- Expanded `.dockerignore`: the previous file excluded only `backend/.env`. Git metadata, private runtime storage, local output, credentials, dependencies, caches and virtual environments are now excluded from the build context.
- Removed seven cache directories: `.pytest_cache/`, `backend/.pytest_cache/`, `backend/app/__pycache__/`, `backend/tests/__pycache__/`, `core/mrclean/__pycache__/`, `core/tests/__pycache__/` and the audit's regenerated `output/repository-finalization/__pycache__/`. Total: 45 regenerable files, 358,057 bytes. No application source files, functions, components, dependencies or test fixtures were deleted.
- Retained useful verification scripts and reports under ignored `output/`. Retained installed dependencies and the freshly verified, ignored frontend build. No confirmed obsolete source implementations or backups required removal.

## Security checks

- `backend/.env` is ignored and untracked. The only deliverable environment file is `.env.example`, containing placeholder secrets.
- Exact local credential matching and common token/private-key patterns found no matches in deliverable files, frontend source/build or blobs in available Git history. Values were never printed. The staged source is checked again before committing. These scans are not proof against every possible secret encoding.
- `npm audit --json` reported zero known vulnerabilities, including development dependencies. No dependency versions were changed. A Python dependency CVE scanner is not installed; no claim of complete Python vulnerability coverage is made.
- Dataset IDs, file-name allowlists and bounded upload handling remain covered by regression tests. Credentials stay backend-only; provider requests use aggregate evidence.
- Authentication and dataset ownership enforcement are not implemented. The API remains intended for trusted local use; possession of a dataset ID permits access. This cleanup does not make it ready for an unauthenticated public deployment.

## Regression results

| Check | Result |
| --- | --- |
| Core and backend pytest | 236 passed, 96 subtests passed |
| Frontend Node suites | 54 entries passed; none skipped |
| Mounted browser tests | Twelve AI-panel scenarios and nine lifecycle scenarios passed |
| Real browser / Vite / FastAPI / SQLite | Both tamengl workflows passed, including explicit MinHash |
| Restart and immutable exports | Two completed datasets and twelve historical CSV/audit files preserved |
| TypeScript | Passed, including unused-symbol checks |
| Vite production build | Passed; existing main-chunk size warning remains |
| Gemini through actual FastAPI | English summary and Tamil/Tanglish issue explanations: HTTP 200, source `gemini`, cache hits verified |
| Disabled-provider fallback | All three language summaries: HTTP 200, source `rule_based`, PDF retrieval passed |
| Git whitespace | Unstaged and staged checks must pass before commit |

The live provider verification used an isolated database/storage, a read-only copy of tamengl.csv, and process-only `gemini-3.1-flash-lite` / 60-second overrides. `backend/.env` was preserved. All dataset tests used temporary storage. Existing user data and non-AI algorithms were checked against a hash baseline after testing.

There is no configured standalone ESLint/Ruff/Flake8 command in this repository, and those linters are not installed. Python syntax/import-use checks, Node syntax checks and strict TypeScript checks were run instead; they are not substitutes for a full lint suite. No tests were removed or weakened. The first pytest invocation omitted the documented `core/tests` helper path; rerunning with the README configuration passed the complete suite. One installed pytest plugin emits an existing deprecation warning.

## Reproduction

From the repository root in PowerShell, using the existing Python environment:

```powershell
$env:PYTHONPATH="core;core/tests;backend"
$testRoot=Join-Path $env:TEMP ("mrclean-tests-"+[guid]::NewGuid().ToString("N"))
C:\Python313\python.exe -B -m pytest core/tests backend/tests -q -p no:cacheprovider --basetemp $testRoot

# Set this to your own local tamengl.csv. Its contents are not committed.
$env:MRCLEAN_LIVE_DATASET="C:\path\to\tamengl.csv"
$env:MRCLEAN_TEST_PYTHON="C:\Python313\python.exe"
node --test frontend/tests/*.test.mjs

Push-Location frontend
npm.cmd run typecheck
npm.cmd run build
npm.cmd audit
Pop-Location
git diff --check
git diff --cached --check
```

Detailed local evidence and the delivery manifest are retained under ignored `output/repository-finalization/`. No push or history rewrite is part of this delivery. Existing limitations documented in README, including PostgreSQL/deployment verification, background-job durability and optional real semantic-model inference, remain unchanged.
