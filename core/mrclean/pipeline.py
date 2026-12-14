import argparse
import json

from . import checks
from .leakage import find_leakage
from .similarity import find_matches
from .ingestion import load_csv


def analyze(path, text_col, label_col, split_col=None, threshold=0.85, use_minhash=False, semantic=False):
    columns, rows = load_csv(path, text_col, label_col)
    if split_col and split_col not in columns:
        raise ValueError(f"Column '{split_col}' not found. Available: {columns}")
    pairs, groups, stats = find_matches(rows, text_col, threshold, use_minhash=use_minhash)
    meaning = []
    if semantic:
        from .semantic import semantic_pairs
        meaning = semantic_pairs([r[text_col] for r in rows])
    return {
        "total_records": len(rows),
        "exact_duplicates": checks.exact_duplicates(rows, text_col),
        "label_conflicts": checks.label_conflicts(rows, text_col, label_col),
        "missing_values": checks.missing_values(rows, columns),
        "formatting_issues": checks.formatting_issues(rows, text_col),
        "class_balance": checks.class_balance(rows, label_col),
        "similar_pairs": pairs,
        "semantic_pairs": meaning,
        "similar_groups": groups,
        "group_label_conflicts": checks.group_conflicts(rows, groups, label_col),
        "leakage": find_leakage(rows, groups, split_col) if split_col else "not checked: no split column",
        "similarity_stats": stats,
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
