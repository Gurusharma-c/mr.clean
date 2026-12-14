from collections import Counter


def language(text):
    tamil = any("\u0b80" <= c <= "\u0bff" for c in text)
    latin = any(c.isascii() and c.isalpha() for c in text)
    return "mixed script" if tamil and latin else "Tamil script" if tamil else "Latin script" if latin else "other"


def health(report, rows, text_col):
    total = len(rows) or 1

    def share(groups):
        found = {n if isinstance(n, int) else n[0] for g in groups for n in g}
        return {"rows": len(found), "percent": round(100 * len(found) / total, 2)}

    leakage = report["leakage"] if isinstance(report["leakage"], list) else None
    out = {"total_records": len(rows),
           "exact_duplicates": share(report["exact_duplicates"]),
           "similar_candidates": share(report["similar_groups"]),
           "possible_leakage": None if leakage is None else share(leakage),
           "label_conflicts": share(report["group_label_conflicts"]),
           "missing_cells": len(report["missing_values"]),
           "class_balance": report["class_balance"],
           "script_distribution": dict(Counter(language(r[text_col]) for r in rows))}
    actions = []
    if leakage:
        actions.append("High: review train-test leakage before evaluating a model.")
    if report["group_label_conflicts"]:
        actions.append("High: review similar records with different labels.")
    if report["exact_duplicates"]:
        actions.append("Medium: review duplicate records.")
    shares = [v["count"] for v in report["class_balance"].values()]
    if shares and max(shares) > 3 * min(shares):
        actions.append("Medium: classes are imbalanced; report macro F1.")
    out["recommended_actions"] = actions
    return out
