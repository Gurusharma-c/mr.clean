import re
import unicodedata
from collections import Counter, defaultdict

from .preprocessing import cell_text, is_missing, normalize

# Row numbers are 1-based data rows (the header is not counted).


def exact_duplicates(rows, text_col, normalized=None):
    groups = defaultdict(list)
    keys = normalized if normalized is not None else (normalize(row[text_col]) for row in rows)
    for number, key in enumerate(keys, 1):
        if key:
            groups[key].append(number)
    return [numbers for numbers in groups.values() if len(numbers) > 1]


def label_conflicts(rows, text_col, label_col, normalized=None):
    seen = defaultdict(list)
    for number, row in enumerate(rows, 1):
        key = normalized[number - 1] if normalized is not None else normalize(row[text_col])
        label = normalize(row[label_col])
        if key and label:
            seen[key].append((number, label))
    return [items for items in seen.values() if len({l for _, l in items}) > 1]


def missing_values(rows, columns):
    return [(number, col)
            for number, row in enumerate(rows, 1)
            for col in columns
            if is_missing(row.get(col))]


def formatting_issues(rows, text_col):
    found = []
    for number, row in enumerate(rows, 1):
        text = cell_text(row.get(text_col))
        if is_missing(row.get(text_col)):
            continue
        problems = []
        if text != text.strip():
            problems.append("leading/trailing space")
        if re.search(r"\s{2,}", text.strip()):
            problems.append("repeated spaces")
        if text != unicodedata.normalize("NFC", text):
            problems.append("not NFC Unicode")
        if problems:
            found.append((number, problems))
    return found


def class_balance(rows, label_col):
    counts = Counter(normalize(r[label_col]) for r in rows)
    counts.pop("", None)
    total = sum(counts.values())
    return {label: {"count": n, "percent": round(100 * n / total, 1)}
            for label, n in counts.most_common()}


def group_conflicts(rows, groups, label_col):
    """Similar-text groups whose rows carry different labels."""
    found = []
    for group in groups:
        labels = {n: normalize(rows[n - 1][label_col]) for n in group}
        if len({l for l in labels.values() if l}) > 1:
            found.append(labels)
    return found
