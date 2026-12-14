from .ingestion import load_csv
from .preprocessing import normalize


def compare(old, new, text_col, label_col):
    def index(path):
        found = {}
        for r in load_csv(path, text_col, label_col)[1]:
            found.setdefault(normalize(r[text_col]), set()).add(normalize(r[label_col]))
        return found
    a, b = index(old), index(new)
    return {"added": sorted(b.keys() - a.keys()), "removed": sorted(a.keys() - b.keys()),
            "relabelled": sorted(k for k in a.keys() & b.keys() if a[k] != b[k])}
