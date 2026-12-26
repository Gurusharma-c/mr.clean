"""Step 3: write an issue report, then apply only the user's decisions."""
import argparse
import csv
import os
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .ingestion import load_csv
from .pipeline import analyze
from . import publication

FIELDS = ["row", "issue", "related_rows", "text", "label", "action", "new_label"]
_export_lock = publication.export_lock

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
        if pair.get("negation_warning"):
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


def apply_decisions(source, decisions, out_dir, text_col, label_col, request_id=None):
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

    if request_id is not None and (not isinstance(request_id, str) or not request_id.strip()
                                   or len(request_id) > 128):
        raise ValueError("A retry key must contain between 1 and 128 characters.")
    source_hash = hashlib.sha256(Path(source).read_bytes()).hexdigest()
    receipt = Path(decisions).read_bytes()
    fingerprint = hashlib.sha256(json.dumps(
        {"source": source_hash, "text": text_col, "label": label_col,
         "decisions": sorted(chosen.items())}, sort_keys=True).encode()).hexdigest()

    def write_version(stage, export_id):
        version_csv = stage / "cleaned_dataset.csv"
        changes = []
        with open(version_csv, "x", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, columns)
            writer.writeheader()
            for number, row in enumerate(rows, 1):
                action, new_label = chosen.get(number, ("keep", ""))
                if number in chosen:
                    changes.append({"row": number, "action": action,
                                    "old_label": row[label_col], "new_label": new_label,
                                    "text": row[text_col]})
                if action != "remove":
                    writer.writerow({**row, label_col: new_label} if action == "relabel" else row)
            stream.flush()
            os.fsync(stream.fileno())
        entry = {
            "export_id": export_id, "source": str(source), "source_sha256": source_hash,
            "applied_at": datetime.now(timezone.utc).isoformat(), "decisions": changes,
            "dataset_file": f"exports/{export_id}/cleaned_dataset.csv",
            "audit_file": f"exports/{export_id}/audit_log.json",
            "receipt_file": f"exports/{export_id}/decisions.csv",
            "dataset_sha256": hashlib.sha256(version_csv.read_bytes()).hexdigest(),
            "receipt_sha256": hashlib.sha256(receipt).hexdigest(),
        }
        if request_id is not None:
            entry.update(request_id=request_id, request_fingerprint=fingerprint)
        publication.write_bytes(stage / "decisions.csv", receipt)
        publication.write_json(stage / "audit_log.json", entry)
        written_columns, written_rows = load_csv(version_csv, text_col, label_col)
        if written_columns != columns or len(written_rows) != len(rows) - sum(
                action == "remove" for action, _ in chosen.values()):
            raise ValueError("Export validation failed before publication.")
        if json.loads((stage / "audit_log.json").read_text(encoding="utf-8")) != entry:
            raise ValueError("Audit validation failed before publication.")
        if (stage / "decisions.csv").read_bytes() != receipt:
            raise ValueError("Receipt validation failed before publication.")
        return entry

    exported = None
    try:
        with _export_lock(out_dir):
            exported = publication.publish(out_dir, write_version, request_id, fingerprint,
                                           {Path(source).resolve(), Path(decisions).resolve()})
    except publication.LockReleaseError as error:
        if exported is None:
            if isinstance(error.operation_error, publication.PublicationUncertainError):
                uncertain = error.operation_error
                raise publication.PublicationUncertainError(
                    uncertain.export_id, uncertain.request_id, str(error)) from error
            raise
        exported = {**exported, "warnings": [*exported.get("warnings", []),
                    f"Export committed; {error}"]}
    return exported


def recover_exports(out_dir):
    """Retry cleanup of application-owned unpublished work; retain completed history."""
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    with _export_lock(directory):
        publication.recover_unpublished(directory)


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
