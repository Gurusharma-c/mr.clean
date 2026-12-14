import io
import csv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mrclean import evaluate

STARTER = Path(__file__).parents[2] / "data" / "benchmark" / "starter_pairs.csv"
TEMPLATE = Path(__file__).parents[2] / "data" / "benchmark" / "independent_pairs_template.csv"


class TestUnicodeOutput(unittest.TestCase):
    def test_configure_stdout_requests_utf8_when_supported(self):
        class Utf8Stdout(io.StringIO):
            encoding = None

            def reconfigure(self, encoding=None):
                self.encoding = encoding

        stdout = Utf8Stdout()
        with patch.object(evaluate.sys, "stdout", stdout):
            evaluate.configure_stdout()
        self.assertEqual(stdout.encoding, "utf-8")

    def test_safe_print_falls_back_without_crashing(self):
        class Cp1252Stdout:
            encoding = "cp1252"

            def __init__(self):
                self.output = ""

            def write(self, text):
                text.encode("cp1252")
                self.output += text
                return len(text)

            def flush(self):
                pass

        stdout = Cp1252Stdout()
        with patch.object(evaluate.sys, "stdout", stdout):
            evaluate.safe_print("எனக்கு பிடிக்கும்")
        self.assertIn("\\u0", stdout.output)


class TestBenchmarkEvaluation(unittest.TestCase):
    def write_csv(self, directory, rows):
        path = Path(directory) / "pairs.csv"
        with path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.writer(output)
            writer.writerows(rows)
        return path

    def test_confusion_errors_and_slices(self):
        rows = [
            ["pair_id", "text_a", "text_b", "language", "category", "match", "notes"],
            ["p1", "same", "same", "Tamil-Tamil", "exact_duplicate", "yes", ""],
            ["p2", "same", "other", "English-English", "negation_difference", "no", ""],
            ["p3", "other", "same", "Tanglish-Tanglish", "near_duplicate", "yes", ""],
            ["p4", "other", "other", "Tamil-Tanglish", "hard_negative", "no", ""],
        ]
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_csv(tmp, rows)
            with patch.dict(evaluate.METHODS, {"fixture": lambda a, b: a == "same"}, clear=True):
                result = evaluate.evaluate(path)["fixture"]

        self.assertEqual(result["confusion_matrix"], {
            "true_positive": 1,
            "false_positive": 1,
            "true_negative": 1,
            "false_negative": 1,
        })
        self.assertEqual((result["precision"], result["recall"], result["f1"]), (0.5, 0.5, 0.5))
        self.assertEqual([row["pair_id"] for row in result["false_positives"]], ["p2"])
        self.assertEqual([row["pair_id"] for row in result["false_negatives"]], ["p3"])
        self.assertEqual(result["per_language"]["Tamil-Tamil"]["confusion_matrix"]["true_positive"], 1)
        self.assertEqual(result["per_category"]["hard_negative"]["confusion_matrix"]["true_negative"], 1)

    def test_mrclean_counts_exact_duplicates_as_matches(self):
        self.assertTrue(evaluate.mrclean("same text", "same text"))

    def test_unlabelled_and_invalid_labels_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self.write_csv(tmp, [
                ["pair_id", "text_a", "text_b", "language", "category", "match", "notes"],
                ["p1", "a", "b", "English-English", "hard_negative", "", ""],
            ])
            with self.assertRaisesRegex(ValueError, "match must be yes or no"):
                evaluate.evaluate(path)

    def test_existing_starter_without_slices_still_evaluates(self):
        result = evaluate.evaluate(STARTER)
        self.assertIn("long vowels", result)
        self.assertEqual(set(result["mrclean"]["per_language"]), {"unspecified"})

    def test_unlabelled_template_is_not_evaluated(self):
        with self.assertRaisesRegex(ValueError, "No labelled pairs found"):
            evaluate.evaluate(TEMPLATE)
