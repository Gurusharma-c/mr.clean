def leak_free_train(rows, groups, split_col, test_name="test"):
    """Row numbers to drop from non-test data: anything grouped with a test row."""
    drop = set()
    for group in groups:
        splits = {n: rows[n - 1][split_col].strip().lower() for n in group}
        if test_name in splits.values():
            drop.update(n for n, s in splits.items() if s != test_name)
    return sorted(drop)
