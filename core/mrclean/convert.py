"""Turn TSV, JSON, JSONL or XLSX into a CSV copy. The source is not changed."""
import csv
import json
from pathlib import Path


def to_csv(source, target):
    source, ext = Path(source), Path(source).suffix.lower()
    if ext == ".csv":
        target_bytes = source.read_bytes()
        Path(target).write_bytes(target_bytes)
        return
    if ext == ".tsv":
        with open(source, encoding="utf-8-sig", newline="") as f:
            table = list(csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE))
    elif ext in (".json", ".jsonl"):
        text = source.read_text(encoding="utf-8-sig")
        items = (json.loads(text) if ext == ".json"
                 else [json.loads(l) for l in text.split("\n") if l.strip()])
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            raise ValueError("JSON must be a list of objects")
        header = list(dict.fromkeys(k for i in items for k in i))
        table = [header] + [[i.get(k, "") for k in header] for i in items]
    elif ext == ".xlsx":
        from openpyxl import load_workbook
        book = load_workbook(source, read_only=True, data_only=True)
        try:
            table = [["" if v is None else v for v in r] for r in book.active.iter_rows(values_only=True)]
        finally:
            book.close()
    else:
        raise ValueError(f"Unsupported file type: {ext}")
    with open(target, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows(table)
