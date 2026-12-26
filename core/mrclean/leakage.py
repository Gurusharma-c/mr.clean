from .preprocessing import normalize


def find_leakage(rows, groups, split_col):
    """Groups that contain rows from more than one split."""
    leaks = []
    for group in groups:
        splits = {n: normalize(rows[n - 1].get(split_col)) for n in group}
        if len({s for s in splits.values() if s}) > 1:
            leaks.append(splits)
    return leaks
