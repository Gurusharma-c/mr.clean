import unittest
from pathlib import Path

from mrclean.pipeline import analyze

SAMPLE = Path(__file__).parents[2] / "data" / "samples" / "sample.csv"


class TestExactChecks(unittest.TestCase):
    def setUp(self):
        self.report = analyze(SAMPLE, "text", "label")

    def test_duplicates(self):
        self.assertEqual(self.report["exact_duplicates"], [[1, 2], [5, 6]])

    def test_conflicts(self):
        self.assertEqual(self.report["label_conflicts"], [[(5, "negative"), (6, "positive")]])

    def test_missing(self):
        self.assertEqual(self.report["missing_values"], [(7, "text"), (8, "label")])

    def test_formatting(self):
        self.assertEqual([n for n, _ in self.report["formatting_issues"]], [2])

    def test_balance(self):
        self.assertEqual(self.report["class_balance"]["positive"]["count"], 5)


if __name__ == "__main__":
    unittest.main()
