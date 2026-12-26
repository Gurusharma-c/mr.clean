import csv

from .preprocessing import cell_text

csv.field_size_limit(20 * 1024 * 1024)


def load_table(path):
    """Read actual headers and cells without assuming any column names."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        columns = reader.fieldnames or []
        # Preserve the old header bound while allowing long lyric data cells.
        if any(len(column) > 131_072 for column in columns):
            raise ValueError("Column headers cannot exceed 131,072 characters.")
        seen, duplicates = set(), set()
        for column in columns:
            if column in seen:
                duplicates.add(column)
            seen.add(column)
        if duplicates:
            raise ValueError(f"Duplicate column names: {sorted(duplicates)}")
        if any(not column.strip() for column in columns):
            raise ValueError("Every dataset column must have a non-empty header.")
        rows = []
        for number, row in enumerate(reader, start=1):
            if None in row:
                raise ValueError(f"Data row {number} has more values than the header")
            rows.append({column: cell_text(row.get(column)) for column in columns})
    return columns, rows


def validate_columns(columns, text_col, label_col, split_col=None):
    for role, column in (("text", text_col), ("label", label_col)):
        if not isinstance(column, str) or not column.strip():
            raise ValueError(f"Select a {role} column before starting analysis.")
        if column not in columns:
            raise ValueError(f"Column '{column}' not found. Available: {columns}")
    if split_col and split_col.strip() and split_col not in columns:
        raise ValueError(f"Split column '{split_col}' not found. Available: {columns}")


def load_csv(path, text_col, label_col):
    """Read a CSV without changing it. Returns (columns, rows)."""
    columns, rows = load_table(path)
    validate_columns(columns, text_col, label_col)
    return columns, rows
