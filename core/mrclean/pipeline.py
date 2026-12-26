import argparse
import json
from time import perf_counter

from . import checks
from .leakage import find_leakage
from .similarity import find_matches
from .ingestion import load_csv, validate_columns
from .preprocessing import analysis_text, normalize


def analyze(path, text_col, label_col, split_col=None, threshold=0.85, use_minhash=False, semantic=False,
            progress=None):
    timings = {}
    def run(name, function):
        if progress:
            progress(name)
        start = perf_counter()
        result = function()
        timings[name] = perf_counter() - start
        return result

    if progress:
        progress("Reading dataset")
    started = perf_counter()
    columns, rows = load_csv(path, text_col, label_col)
    validate_columns(columns, text_col, label_col, split_col)
    timings["Reading dataset"] = perf_counter() - started
    split_col = split_col if split_col and split_col.strip() else None
    parsed = run("Parsing lyric lists", lambda: [{col: analysis_text(value) for col, value in row.items()} for row in rows])
    missing = run("Checking missing values", lambda: checks.missing_values(parsed, columns))
    normalized = run("Normalizing text", lambda: [normalize(row[text_col]) for row in parsed])
    exact = run("Detecting exact duplicates", lambda: checks.exact_duplicates(parsed, text_col, normalized))
    pairs, groups, stats = run("Comparing similar records", lambda: find_matches(
        parsed, text_col, threshold, use_minhash=use_minhash, normalized=normalized, progress=progress))
    meaning = []
    if semantic:
        from .semantic import semantic_pairs
        meaning = run("Semantic matching", lambda: semantic_pairs([r[text_col] for r in parsed]))
    return {
        "total_records": len(rows),
        "exact_duplicates": exact,
        "label_conflicts": run("Checking label conflicts", lambda: checks.label_conflicts(parsed, text_col, label_col, normalized)),
        "missing_values": missing,
        "formatting_issues": run("Checking formatting", lambda: checks.formatting_issues(rows, text_col)),
        "class_balance": checks.class_balance(parsed, label_col),
        "similar_pairs": pairs,
        "semantic_pairs": meaning,
        "similar_groups": groups,
        "group_label_conflicts": checks.group_conflicts(rows, groups, label_col),
        "leakage": run("Checking leakage", lambda: find_leakage(parsed, groups, split_col)) if split_col else "not checked: no split column",
        "similarity_stats": stats,
        "timings": timings,
    }


def main():
    parser = argparse.ArgumentParser(description="Mr.clean exact checks")
    parser.add_argument("csv_path")
    parser.add_argument("--text", default="text")
    parser.add_argument("--label", default="label")
    parser.add_argument("--split")
    parser.add_argument("--threshold", type=float, default=0.85)
    args = parser.parse_args()
    report = analyze(args.csv_path, args.text, args.label, args.split, args.threshold)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
