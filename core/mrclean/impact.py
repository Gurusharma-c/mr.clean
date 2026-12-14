"""Train the same simple model on two training sets and score both on one fixed test set."""
from .ingestion import load_csv
from .preprocessing import normalize


def impact(original_train, cleaned_train, test, text_col, label_col):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, f1_score
    from sklearn.pipeline import make_pipeline

    def read(path):
        rows = load_csv(path, text_col, label_col)[1]
        return [(normalize(r[text_col]), normalize(r[label_col])) for r in rows]

    held_out = read(test)
    if not held_out:
        raise ValueError("Test data is empty. Add at least one test row and run the check again.")
    missing_test = sum(not text or not label for text, label in held_out)
    if missing_test:
        raise ValueError(
            f"Test data contains {missing_test} row(s) with missing text or label. "
            f"Fill or remove those rows and run the check again.")
    seen = {t for t, _ in held_out}
    result = {}
    for name, path in (("original", original_train), ("cleaned", cleaned_train)):
        rows = read(path)
        missing = sum(not text or not label for text, label in rows)
        if missing:
            raise ValueError(
                f"{name.capitalize()} training data contains {missing} row(s) with missing text or label. "
                f"Fill or remove those rows and run the check again.")
        train = [(text, label) for text, label in rows if text not in seen]
        if not train:
            raise ValueError(
                f"{name.capitalize()} training data is empty after removing test rows. "
                f"Keep some training rows and run the check again.")
        if len({label for _, label in train}) < 2:
            raise ValueError(
                f"{name.capitalize()} training data contains fewer than two classes. "
                f"Add at least two labels and run the check again.")
        model = make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4)),
                              LogisticRegression(max_iter=1000, class_weight="balanced"))
        model.fit(*zip(*train))
        predicted = model.predict([t for t, _ in held_out])
        truth = [y for _, y in held_out]
        result[name] = {"train_rows": len(train), "accuracy": round(accuracy_score(truth, predicted), 3),
                        "macro_f1": round(f1_score(truth, predicted, average="macro"), 3)}
    return result
