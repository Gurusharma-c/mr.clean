from collections import Counter

from .preprocessing import analysis_text, is_missing
from .review import list_issues


def language(text):
    text = analysis_text(text)
    tamil = any("\u0b80" <= c <= "\u0bff" for c in text)
    latin = any(c.isascii() and c.isalpha() for c in text)
    return "mixed script" if tamil and latin else "Tamil script" if tamil else "Latin script" if latin else "other"


def health(report, rows, text_col):
    total = len(rows) or 1

    def share(groups):
        found = {n if isinstance(n, int) else n[0] for g in groups for n in g}
        return {"rows": len(found), "percent": round(100 * len(found) / total, 2)}

    leakage = report["leakage"] if isinstance(report["leakage"], list) else None
    issues = list_issues(report)
    conflict_rows = {n for n, issue, _ in issues if "label conflict" in issue}
    similar_rows = {n for n, issue, _ in issues if issue.startswith("similar") and "label conflict" not in issue}
    out = {"total_records": len(rows),
           "exact_duplicates": share(report["exact_duplicates"]),
           "similar_candidates": share([similar_rows]),
           "possible_leakage": None if leakage is None else share(leakage),
           "label_conflicts": share([conflict_rows]),
           "missing_cells": len(report["missing_values"]),
           "class_balance": report["class_balance"],
           "script_distribution": dict(Counter(language(r[text_col]) for r in rows if not is_missing(r[text_col]))),
           "missing_text_records": sum(is_missing(r[text_col]) for r in rows),
           "duplicate_groups": len(report["exact_duplicates"]),
           "redundant_duplicate_rows": sum(len(group) - 1 for group in report["exact_duplicates"]),
           "missing_rows": len({n for n, _ in report["missing_values"]}),
           "formatting_rows": len({n for n, _ in report["formatting_issues"]}),
           "review_rows": len({n for n, issue, _ in issues if not issue.startswith("formatting:")}),
           "similar_pairs": len(report["similar_pairs"]) + len(report.get("semantic_pairs", []))}
    actions = []
    if leakage:
        actions.append("High: review train-test leakage before evaluating a model.")
    if conflict_rows:
        actions.append("High: review similar records with different labels.")
    if report["exact_duplicates"]:
        actions.append("Medium: review duplicate records.")
    shares = [v["count"] for v in report["class_balance"].values()]
    if shares and max(shares) > 3 * min(shares):
        actions.append("Medium: classes are imbalanced; report macro F1.")
    out["recommended_actions"] = actions
    return out
