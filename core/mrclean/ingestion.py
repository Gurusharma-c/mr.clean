import csv


def load_csv(path, text_col, label_col):
    """Read a CSV without changing it. Returns (columns, rows)."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        columns = reader.fieldnames or []
        seen = set()
        duplicates = set()
        for column in columns:
            if column in seen:
                duplicates.add(column)
            seen.add(column)
        if duplicates:
            raise ValueError(f"Duplicate column names: {sorted(duplicates)}")
        for col in (text_col, label_col):
            if col not in columns:
                raise ValueError(f"Column '{col}' not found. Available: {columns}")
        rows = []
        for number, row in enumerate(reader, start=1):
            if None in row:
                raise ValueError(f"Data row {number} has more values than the header")
            rows.append(row)
    return columns, rows
