from .preprocessing import normalize

TRAIN_SPLITS = frozenset({"train", "training"})


def leak_free_train(rows, groups, split_col, test_name="test"):
    """Drop train/training members only when their group contains the selected test.

    Split names use NFC, whitespace trimming/collapsing and case folding.
    Validation/development, other names and missing values are preserved.
    The selected test name always takes precedence over training aliases.
    """
    test_name = normalize(test_name)
    if not test_name:
        raise ValueError("Select a non-empty test split.")
    drop = set()
    for group in groups:
        splits = {n: normalize(rows[n - 1].get(split_col)) for n in group}
        if test_name in splits.values():
            drop.update(n for n, split in splits.items() if split in TRAIN_SPLITS and split != test_name)
    return sorted(drop)
