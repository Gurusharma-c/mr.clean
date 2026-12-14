import csv
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from mrclean.review import apply_decisions, write_report

SAMPLE = Path(__file__).parents[2] / "data" / "samples" / "split_sample.csv"


class TestReview(unittest.TestCase):
    def test_only_approved_changes(self):
        before = SAMPLE.read_bytes()
        with tempfile.TemporaryDirectory() as tmp:
            issues = Path(tmp) / "issues_report.csv"
            write_report(SAMPLE, issues, "text", "label", "split")
            with open(issues, encoding="utf-8-sig", newline="") as f:
                items = list(csv.DictReader(f))
            for item in items:
                if item["row"] == "2":
                    item["action"] = "remove"
                if item["row"] == "3":
                    item["action"], item["new_label"] = "relabel", "Positive"
            with open(issues, "w", encoding="utf-8-sig", newline="") as f:
                writer = csv.DictWriter(f, items[0].keys())
                writer.writeheader()
                writer.writerows(items)
            apply_decisions(SAMPLE, issues, tmp, "text", "label")
            with open(Path(tmp) / "cleaned_dataset.csv", encoding="utf-8", newline="") as f:
                cleaned = list(csv.DictReader(f))
        self.assertEqual(len(cleaned), 4)
        self.assertEqual(cleaned[1]["label"], "Positive")
        self.assertEqual(SAMPLE.read_bytes(), before)

    def write_fixture(self, directory, decisions):
        source = Path(directory) / "source.csv"
        source.write_text("text,label\nalpha,pos\nbeta,neg\n", encoding="utf-8")
        decision_file = Path(directory) / "decisions.csv"
        with decision_file.open("w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(output, ["row", "text", "action", "new_label"])
            writer.writeheader()
            writer.writerows(decisions)
        return source, decision_file

    def test_conflicting_decisions_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, decisions = self.write_fixture(tmp, [
                {"row": "1", "text": "alpha", "action": "remove", "new_label": ""},
                {"row": "1", "text": "alpha", "action": "relabel", "new_label": "new"},
            ])
            with self.assertRaisesRegex(ValueError, "two different decisions"):
                apply_decisions(source, decisions, tmp, "text", "label")
            self.assertFalse((Path(tmp) / "cleaned_dataset.csv").exists())

    def test_duplicate_removal_is_idempotent_and_audit_is_consistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, decisions = self.write_fixture(tmp, [
                {"row": "1", "text": "alpha", "action": "remove", "new_label": ""},
                {"row": "1", "text": "alpha", "action": "remove", "new_label": ""},
            ])
            original = source.read_bytes()
            apply_decisions(source, decisions, tmp, "text", "label")
            apply_decisions(source, decisions, tmp, "text", "label")

            with (Path(tmp) / "cleaned_dataset.csv").open(encoding="utf-8", newline="") as cleaned_file:
                cleaned = list(csv.DictReader(cleaned_file))
            audit = json.loads((Path(tmp) / "audit_log.json").read_text(encoding="utf-8"))
            self.assertEqual([row["text"] for row in cleaned], ["beta"])
            self.assertEqual(len(audit["decisions"]), 1)
            self.assertEqual(audit["decisions"][0]["action"], "remove")
            self.assertEqual(audit["source_sha256"], hashlib.sha256(original).hexdigest())
            self.assertEqual(source.read_bytes(), original)

    def test_invalid_row_ids_are_rejected(self):
        for invalid_row in ("not-a-number", "3"):
            with self.subTest(row=invalid_row), tempfile.TemporaryDirectory() as tmp:
                source, decisions = self.write_fixture(tmp, [
                    {"row": invalid_row, "text": "alpha", "action": "remove", "new_label": ""},
                ])
                with self.assertRaises(ValueError):
                    apply_decisions(source, decisions, tmp, "text", "label")
