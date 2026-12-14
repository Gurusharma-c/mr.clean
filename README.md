# Mr.clean

Step 1: CSV loading and exact checks. Python 3.9+, no extra packages.

    cd core
    python -m mrclean.pipeline ../data/samples/sample.csv --text text --label label
    python -m unittest discover -s tests -t .

## Step 2: near duplicates and leakage

    python -m mrclean.pipeline ../data/samples/split_sample.csv --split split

Rule-based matching only. It does not match translations, and the Tamil/Tanglish rules
can also merge different words (including English ones), so review every match.

## Step 3: review and export

    python -m mrclean.review report ../data/samples/split_sample.csv --split split
    # fill action (keep / remove / relabel) and new_label in output/issues_report.csv
    python -m mrclean.review apply ../data/samples/split_sample.csv

Save the edited file as CSV UTF-8 so Tamil text is preserved.

## Step 4: evaluation

    python -m mrclean.evaluate ../data/benchmark/starter_pairs.csv

The 20 starter pairs were written by an AI assistant and are not an independent benchmark.
Use them only as a smoke test. For a human-labelled benchmark, follow
`data/benchmark/independent_benchmark_spec.md` and annotate
`data/benchmark/independent_pairs_template.csv`. Do not report independent accuracy until
human annotation and adjudication are complete.

## Backend API (from the mr-clean folder)

    pip install -r requirements.txt
    cd backend
    PYTHONPATH=../core uvicorn app.main:app --reload   # docs at http://127.0.0.1:8000/docs
    PYTHONPATH=../core python -m pytest tests

Windows PowerShell: run `$env:PYTHONPATH="../core"` first, then the command without the prefix.
Local use only: no login or rate limit.

Docker with PostgreSQL: set credentials in `backend/.env`, then run
`docker compose --env-file backend/.env up --build`.
Upload options: minhash=true for large files, semantic=true to use embeddings.
Semantic matching is opt-in. Its package is included in `requirements.txt` and is
loaded only when semantic matching is enabled. The default multilingual model,
`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`, downloads during
the first semantic-enabled analysis with valid text; that run needs network
access unless the model is already cached. If the package is missing, install
dependencies from the project root with
`python -m pip install -r requirements.txt`.

Grouping uses one leader per group, so chains of look-alike texts no longer merge into huge groups.

## Frontend

Start the API, then open http://127.0.0.1:8000/ in your browser. No extra packages are needed.
To enable the Explain button, copy `.env.example` to `.env`, add your LLM key and model, and restart the API.
