"""Compare matching methods on hand-labelled pairs: text_a, text_b, match (yes/no)."""
import argparse
import csv
import sys

from .preprocessing import normalize
from .similarity import edit_similarity, find_matches


def mrclean(a, b, keep_long=False):
    pairs, groups, _ = find_matches([{"t": a}, {"t": b}], "t", keep_long=keep_long)
    return bool(groups) or any(not p["negation_warning"] and not p["number_warning"] for p in pairs)


def exact(a, b):
    a, b = normalize(a), normalize(b)
    return bool(a and b and a == b)


def edit(a, b):
    a, b = normalize(a), normalize(b)
    return bool(a and b and edit_similarity(a, b) >= 0.85)


METHODS = {
    "exact": exact,
    "edit distance": edit,
    "mrclean": mrclean,
    "long vowels": lambda a, b: mrclean(a, b, keep_long=True),
}


def configure_stdout():
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (AttributeError, OSError, ValueError):
            pass


def safe_print(text=""):
    try:
        sys.stdout.write(text + "\n")
        sys.stdout.flush()
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "ascii"
        fallback = text.encode(encoding, "backslashreplace").decode(encoding, "replace")
        sys.stdout.write(fallback + "\n")
        sys.stdout.flush()


def evaluate(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        required = {"text_a", "text_b", "match"}
        missing = required - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Missing required columns: {', '.join(sorted(missing))}")
        data = list(reader)
        columns = set(reader.fieldnames or [])
    if not data:
        raise ValueError("No labelled pairs found")

    results = {}
    for name, method in METHODS.items():
        scored = []
        seen_ids = set()
        for number, row in enumerate(data, 1):
            pair_id = (row.get("pair_id") or str(number)).strip()
            if "pair_id" in columns and not pair_id:
                raise ValueError(f"Pair {number}: pair_id cannot be empty")
            if pair_id in seen_ids:
                raise ValueError(f"Duplicate pair_id: {pair_id}")
            seen_ids.add(pair_id)
            truth = (row.get("match") or "").strip().lower()
            if truth not in ("yes", "no"):
                raise ValueError(f"Pair {pair_id}: match must be yes or no, got '{truth}'")
            language = (row.get("language") or "").strip()
            category = (row.get("category") or "").strip()
            if "language" in columns and not language:
                raise ValueError(f"Pair {pair_id}: language cannot be empty")
            if "category" in columns and not category:
                raise ValueError(f"Pair {pair_id}: category cannot be empty")
            text_a, text_b = row.get("text_a") or "", row.get("text_b") or ""
            scored.append({
                "pair_id": pair_id,
                "text_a": text_a,
                "text_b": text_b,
                "language": language or "unspecified",
                "category": category or "unspecified",
                "actual": truth == "yes",
                "predicted": bool(method(text_a, text_b)),
            })

        def metrics(items):
            tp = sum(row["actual"] and row["predicted"] for row in items)
            fp = sum(not row["actual"] and row["predicted"] for row in items)
            tn = sum(not row["actual"] and not row["predicted"] for row in items)
            fn = sum(row["actual"] and not row["predicted"] for row in items)
            precision = tp / (tp + fp) if tp + fp else 0.0
            recall = tp / (tp + fn) if tp + fn else 0.0
            f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
            return {
                "precision": precision,
                "recall": recall,
                "f1": f1,
                "confusion_matrix": {
                    "true_positive": tp,
                    "false_positive": fp,
                    "true_negative": tn,
                    "false_negative": fn,
                },
            }

        def grouped_metrics(field):
            groups = {}
            for row in scored:
                groups.setdefault(row[field], []).append(row)
            return {key: metrics(items) for key, items in sorted(groups.items())}

        false_positives = [
            {**row, "match": "no", "predicted_label": "yes"}
            for row in scored if not row["actual"] and row["predicted"]
        ]
        false_negatives = [
            {**row, "match": "yes", "predicted_label": "no"}
            for row in scored if row["actual"] and not row["predicted"]
        ]
        results[name] = {
            **metrics(scored),
            "mistakes": [(row["text_a"], row["text_b"], "yes" if row["actual"] else "no")
                         for row in scored if row["actual"] != row["predicted"]],
            "false_positives": false_positives,
            "false_negatives": false_negatives,
            "per_language": grouped_metrics("language"),
            "per_category": grouped_metrics("category"),
        }
    return results


def main():
    configure_stdout()
    p = argparse.ArgumentParser(description="Evaluate matching on labelled pairs")
    p.add_argument("pairs_csv")
    results = evaluate(p.parse_args().pairs_csv)
    for name, r in results.items():
        safe_print(f"{name:14} precision {r['precision']:.2f}  recall {r['recall']:.2f}  f1 {r['f1']:.2f}")
        matrix = r["confusion_matrix"]
        safe_print(
            f"  confusion: TP {matrix['true_positive']} FP {matrix['false_positive']} "
            f"TN {matrix['true_negative']} FN {matrix['false_negative']}")
        for group_name in ("per_language", "per_category"):
            safe_print(f"  {group_name.replace('_', ' ')}:")
            for group, metrics in r[group_name].items():
                safe_print(
                    f"    {group}: precision {metrics['precision']:.2f} "
                    f"recall {metrics['recall']:.2f} f1 {metrics['f1']:.2f}")
    safe_print("\nLong-vowel version mistakes:")
    for a, b, truth in results["long vowels"]["mistakes"]:
        safe_print(f"  {a} | {b} | {truth}")
    safe_print("\nMr.clean mistakes (text A | text B | correct answer):")
    for a, b, truth in results["mrclean"]["mistakes"]:
        safe_print(f"  {a} | {b} | {truth}")
    for name in ("long vowels", "mrclean"):
        for label, key in (("false positives", "false_positives"),
                           ("false negatives", "false_negatives")):
            safe_print(f"\n{name} {label}:")
            for row in results[name][key]:
                safe_print(
                    f"  {row['pair_id']} [{row['language']}/{row['category']}] "
                    f"{row['text_a']} | {row['text_b']}")


if __name__ == "__main__":
    main()
