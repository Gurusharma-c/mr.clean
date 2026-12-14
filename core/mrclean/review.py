"""Step 3: write an issue report, then apply only the user's decisions."""
import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .ingestion import load_csv
from .pipeline import analyze

FIELDS = ["row", "issue", "related_rows", "text", "label", "action", "new_label"]


def list_issues(report):
    """One (row, issue, related rows) entry per flagged row."""
    found = []

    def add(rows, issue):
        for row in rows:
            found.append((row, issue, " ".join(str(r) for r in rows if r != row)))

    for group in report["exact_duplicates"]:
        add(group, "exact duplicate")
    for group in report["label_conflicts"]:
        add([n for n, _ in group], "label conflict")
    for group in report["similar_groups"]:
        add(group, "similar group")
    for group in report["group_label_conflicts"]:
        add(list(group), "similar group label conflict")
    for pair in report["similar_pairs"]:
        if pair["negation_warning"]:
            add(pair["rows"], "similar but negation differs")
        elif pair.get("number_warning"):
            add(pair["rows"], "similar but numbers differ")
    for pair in report.get("semantic_pairs", []):
        add(pair["rows"], "similar meaning (review only)")
    if isinstance(report["leakage"], list):
        for group in report["leakage"]:
            add(list(group), "train-test leakage")
    for row, column in report["missing_values"]:
        found.append((row, f"missing value: {column}", ""))
    for row, problems in report["formatting_issues"]:
        found.append((row, "formatting: " + ", ".join(problems), ""))
    return sorted(found)


def write_report(source, out, text_col, label_col, split_col=None, report=None):
    report = report or analyze(source, text_col, label_col, split_col)
    _, rows = load_csv(source, text_col, label_col)
    # "x" refuses to overwrite, so filled-in decisions are never lost
    with open(out, "x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        for number, issue, related in list_issues(report):
            row = rows[number - 1]
            writer.writerow({"row": number, "issue": issue, "related_rows": related,
                             "text": row[text_col], "label": row[label_col]})


def apply_decisions(source, decisions, out_dir, text_col, label_col):
    columns, rows = load_csv(source, text_col, label_col)
    chosen = {}
    with open(decisions, encoding="utf-8-sig", newline="") as f:
        for item in csv.DictReader(f):
            action = (item["action"] or "").strip().lower()
            if not action:
                continue
            number = int(item["row"])
            new_label = (item["new_label"] or "").strip()
            if action not in ("keep", "remove", "relabel"):
                raise ValueError(f"Row {number}: unknown action '{action}'")
            if action == "relabel" and not new_label:
                raise ValueError(f"Row {number}: relabel needs new_label")
            if not 1 <= number <= len(rows) or rows[number - 1][text_col] != item["text"]:
                raise ValueError(f"Row {number} does not match the source file")
            decision = (action, new_label if action == "relabel" else "")
            if chosen.setdefault(number, decision) != decision:
                raise ValueError(f"Row {number} has two different decisions")

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cleaned, log = out_dir / "cleaned_dataset.csv", out_dir / "audit_log.json"
    if cleaned.resolve() == Path(source).resolve():
        raise ValueError("Output would overwrite the original dataset")

    changes = []
    with open(cleaned, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, columns)
        writer.writeheader()
        for number, row in enumerate(rows, 1):
            action, new_label = chosen.get(number, ("keep", ""))
            if number in chosen:
                changes.append({"row": number, "action": action,
                                "old_label": row[label_col], "new_label": new_label,
                                "text": row[text_col]})
            if action == "remove":
                continue
            writer.writerow({**row, label_col: new_label} if action == "relabel" else row)
    log.write_text(json.dumps({
        "source": str(source),
        "source_sha256": hashlib.sha256(Path(source).read_bytes()).hexdigest(),
        "applied_at": datetime.now(timezone.utc).isoformat(),
        "decisions": changes,
    }, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description="Mr.clean review and export")
    p.add_argument("command", choices=["report", "apply"])
    p.add_argument("csv_path")
    p.add_argument("--out", default="output")
    p.add_argument("--text", default="text")
    p.add_argument("--label", default="label")
    p.add_argument("--split")
    a = p.parse_args()
    issues = Path(a.out) / "issues_report.csv"
    if a.command == "report":
        issues.parent.mkdir(parents=True, exist_ok=True)
        write_report(a.csv_path, issues, a.text, a.label, a.split)
        print(f"Fill in the action column in {issues}, then run apply")
    else:
        apply_decisions(a.csv_path, issues, a.out, a.text, a.label)
        print(f"Saved cleaned_dataset.csv and audit_log.json in {a.out}")


if __name__ == "__main__":
    main()
