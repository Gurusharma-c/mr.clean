import csv
import io
import json
import math
import multiprocessing
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from mrclean import checks
from mrclean.convert import to_csv
from mrclean.health import health, language
from mrclean.ingestion import load_csv, load_table, validate_columns
from mrclean.leakage import find_leakage
from mrclean.pipeline import analyze
from mrclean.preprocessing import cell_text, normalize
from mrclean.review import apply_decisions
from mrclean.splitting import leak_free_train


def _export_from_process(source, decisions, directory):
    apply_decisions(source, decisions, directory, "body", "target")


class TestPhase1Columns(unittest.TestCase):
    def test_actual_arbitrary_headers(self):
        for text, label in (("Tanglishlyrics", "Mood"), ("Movie", "Mood"),
                            ("Text", "Label"), ("user sentence", "target state")):
            with self.subTest(text=text), tempfile.TemporaryDirectory() as tmp:
                source = Path(tmp) / "input.csv"
                source.write_text(f"{text},{label},partition\nhello,pos,train\n", encoding="utf-8")
                columns, rows = load_table(source)
                self.assertEqual(columns, [text, label, "partition"])
                validate_columns(columns, text, label, "partition")
                self.assertEqual(analyze(source, text, label)["total_records"], 1)

    def test_empty_required_selections_have_clear_errors(self):
        for text, label, role in (("", "Mood", "text"), ("  ", "Mood", "text"),
                                  ("Movie", "", "label"), ("Movie", " ", "label")):
            with self.subTest(role=role), self.assertRaisesRegex(ValueError, "Select a " + role):
                validate_columns(["Movie", "Mood"], text, label)

    def test_unknown_selected_columns_are_rejected(self):
        for args in (("absent", "Mood", None), ("Movie", "absent", None),
                     ("Movie", "Mood", "absent")):
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, "not found"):
                validate_columns(["Movie", "Mood"], *args)

    def test_split_is_optional_and_names_are_case_sensitive(self):
        validate_columns(["Text", "Label"], "Text", "Label", "")
        validate_columns(["Text", "Label"], "Text", "Label", "   ")
        with self.assertRaisesRegex(ValueError, "not found"):
            validate_columns(["Text", "Label"], "text", "Label")

    def test_blank_headers_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "input.csv"
            source.write_text("Movie, ,Mood\nhello,x,pos\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "non-empty header"):
                load_table(source)

    def test_json_jsonl_and_tsv_keep_headers_and_original(self):
        cases = [
            ("json", '[{"Tanglishlyrics":"vanakkam","Mood":null,"Movie":"A"},{"Tanglishlyrics":NaN,"Mood":"pos","Movie":"B"}]'),
            ("jsonl", '{"Tanglishlyrics":"vanakkam","Mood":null,"Movie":"A"}\n'),
            ("tsv", "Tanglishlyrics\tMood\tMovie\nvanakkam\t\tA\n"),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for extension, content in cases:
                with self.subTest(extension=extension):
                    source, target = Path(tmp) / ("input." + extension), Path(tmp) / "data.csv"
                    source.write_text(content, encoding="utf-8")
                    original = source.read_bytes()
                    to_csv(source, target)
                    columns, rows = load_csv(target, "Tanglishlyrics", "Mood")
                    self.assertEqual(columns, ["Tanglishlyrics", "Mood", "Movie"])
                    self.assertEqual(rows[0]["Mood"], "")
                    if extension == "json":
                        self.assertEqual(rows[1]["Tanglishlyrics"], "")
                    self.assertEqual(source.read_bytes(), original)


class TestPhase1MissingValues(unittest.TestCase):
    def test_none_nan_and_blank_are_missing_but_zero_is_not(self):
        for value in (None, float("nan"), "", "  \t"):
            self.assertEqual(normalize(value), "")
        self.assertEqual(normalize(0), "0")
        self.assertEqual(cell_text("NaN"), "NaN")  # literal text is not a numeric NaN
        self.assertEqual(language(None), "other")
        self.assertEqual(language(float("nan")), "other")

    def test_checks_accept_typed_missing_cells(self):
        rows = [{"body": None, "target": float("nan"), "partition": " "},
                {"body": float("nan"), "target": None, "partition": None},
                {"body": 0, "target": 0, "partition": "train"}]
        missing = checks.missing_values(rows, ["body", "target", "partition"])
        self.assertEqual(missing, [(1, "body"), (1, "target"), (1, "partition"),
                                   (2, "body"), (2, "target"), (2, "partition")])
        self.assertEqual(checks.formatting_issues(rows, "body"), [])
        self.assertEqual(checks.exact_duplicates(rows, "body"), [])
        self.assertEqual(checks.class_balance(rows, "target")["0"]["count"], 1)

    def test_short_rows_survive_analysis_and_health(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "input.csv"
            source.write_text("target,partition,body\npos\nneg,test,\npos,train,hello\n", encoding="utf-8")
            report = analyze(source, "body", "target", "partition")
            columns, rows = load_csv(source, "body", "target")
            self.assertEqual(rows[0], {"target": "pos", "partition": "", "body": ""})
            self.assertEqual(report["missing_values"], [(1, "partition"), (1, "body"), (2, "body")])
            self.assertEqual(health(report, rows, "body")["total_records"], 3)

    def test_missing_labels_are_reported_without_false_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "input.csv"
            source.write_text("body,target\nhello,\nhello, \nhello,pos\n", encoding="utf-8")
            report = analyze(source, "body", "target")
            self.assertEqual(report["label_conflicts"], [])
            self.assertEqual(report["missing_values"], [(1, "target"), (2, "target")])


class TestPhase1Leakage(unittest.TestCase):
    def test_single_train_test_pair_preserves_test(self):
        rows = [{"partition": "train"}, {"partition": "test"}]
        self.assertEqual(leak_free_train(rows, [[1, 2]], "partition"), [1])

    def test_multiple_members_and_test_rows(self):
        rows = [{"partition": split} for split in ("train", "test", "validation", "test", "train")]
        # Phase 1.2 explicitly preserves validation records as well as test rows.
        self.assertEqual(leak_free_train(rows, [[1, 2, 3, 4, 5]], "partition"), [1, 5])
        self.assertNotIn(3, leak_free_train(rows, [[1, 2, 3, 4, 5]], "partition"))

    def test_repeated_rows_in_one_split_are_preserved(self):
        for split in ("train", "test", "validation"):
            rows = [{"partition": split}, {"partition": split}]
            self.assertEqual(leak_free_train(rows, [[1, 2]], "partition"), [])
            self.assertEqual(find_leakage(rows, [[1, 2]], "partition"), [])

    def test_train_validation_overlap_is_not_removed_for_test(self):
        rows = [{"partition": "train"}, {"partition": "validation"}]
        self.assertEqual(len(find_leakage(rows, [[1, 2]], "partition")), 1)
        self.assertEqual(leak_free_train(rows, [[1, 2]], "partition"), [])

    def test_missing_splits_are_preserved_and_safe(self):
        rows = [{"partition": value} for value in ("test", None, float("nan"), "", " ", "train")]
        self.assertEqual(leak_free_train(rows, [[1, 2, 3, 4, 5, 6]], "partition"), [6])
        self.assertEqual(find_leakage(rows, [[1, 2, 3, 4, 5, 6]], "partition")[0][2], "")

    def test_custom_test_name_and_normalization(self):
        rows = [{"partition": " TRAIN "}, {"partition": " HoldOut "}, {"partition": None}]
        self.assertEqual(leak_free_train(rows, [[1, 2, 3]], "partition", " HOLDOUT "), [1])

    def test_no_groups_or_no_selected_test(self):
        rows = [{"partition": "train"}, {"partition": "test"}]
        self.assertEqual(leak_free_train(rows, [], "partition"), [])
        self.assertEqual(leak_free_train(rows, [[1, 2]], "partition", "absent"), [])

    def test_blank_test_name_is_rejected(self):
        for name in ("", " ", None, float("nan")):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "non-empty test"):
                leak_free_train([], [], "partition", name)


class TestPhase1Exports(unittest.TestCase):
    def fixture(self, directory, action="remove", label=""):
        source, decisions = Path(directory) / "source.csv", Path(directory) / "decisions.csv"
        source.write_text('body,target,extra\n"hello, world",pos,"line one\nline two"\nvanakkam,neg,other\n',
                          encoding="utf-8", newline="")
        with decisions.open("w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(output, ["row", "text", "action", "new_label"])
            writer.writeheader()
            if action:
                writer.writerow({"row": 1, "text": "hello, world", "action": action, "new_label": label})
        return source, decisions

    def test_repeated_exports_keep_previous_artifacts_and_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, decisions = self.fixture(tmp)
            original = source.read_bytes()
            first = apply_decisions(source, decisions, tmp, "body", "target")
            snapshot = (Path(tmp) / first["dataset_file"]).read_bytes()
            self.fixture(tmp, "relabel", "updated")
            second = apply_decisions(source, decisions, tmp, "body", "target")
            audit = json.loads((Path(tmp) / "audit_log.json").read_text(encoding="utf-8"))
            self.assertNotEqual(first["export_id"], second["export_id"])
            self.assertEqual(audit["history"], [first, second])
            self.assertEqual((Path(tmp) / first["dataset_file"]).read_bytes(), snapshot)
            self.assertEqual(json.loads((Path(tmp) / first["audit_file"]).read_text(encoding="utf-8")), first)
            columns, rows = load_csv(Path(tmp) / "cleaned_dataset.csv", "body", "target")
            self.assertEqual(columns, ["body", "target", "extra"])
            self.assertEqual(rows[0], {"body": "hello, world", "target": "updated", "extra": "line one\nline two"})
            self.assertEqual(source.read_bytes(), original)

    def test_identical_exports_keep_history_without_duplicate_latest_decisions(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, decisions = self.fixture(tmp)
            for _ in range(2):
                apply_decisions(source, decisions, tmp, "body", "target")
            audit = json.loads((Path(tmp) / "audit_log.json").read_text(encoding="utf-8"))
            self.assertEqual(len(audit["history"]), 2)
            self.assertEqual(len(audit["decisions"]), 1)
            self.assertEqual(len(load_csv(Path(tmp) / "cleaned_dataset.csv", "body", "target")[1]), 1)

    def test_empty_decisions_export_unchanged_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, decisions = self.fixture(tmp, "")
            before = load_csv(source, "body", "target")
            exported = apply_decisions(source, decisions, tmp, "body", "target")
            self.assertEqual(load_csv(Path(tmp) / exported["dataset_file"], "body", "target"), before)
            self.assertEqual(exported["decisions"], [])

    def test_invalid_decisions_leave_latest_export_and_history_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, decisions = self.fixture(tmp)
            apply_decisions(source, decisions, tmp, "body", "target")
            latest = {name: (Path(tmp) / name).read_bytes() for name in ("cleaned_dataset.csv", "audit_log.json")}
            self.fixture(tmp, "invalid")
            with self.assertRaisesRegex(ValueError, "unknown action"):
                apply_decisions(source, decisions, tmp, "body", "target")
            for name, content in latest.items():
                self.assertEqual((Path(tmp) / name).read_bytes(), content)

    def test_legacy_audit_and_csv_are_archived(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, decisions = self.fixture(tmp)
            previous = {"source": str(source), "source_sha256": "legacy", "applied_at": "earlier",
                        "decisions": [{"row": 2, "action": "keep"}]}
            (Path(tmp) / "audit_log.json").write_text(json.dumps(previous), encoding="utf-8")
            (Path(tmp) / "cleaned_dataset.csv").write_text("legacy csv", encoding="utf-8")
            apply_decisions(source, decisions, tmp, "body", "target")
            history = json.loads((Path(tmp) / "audit_log.json").read_text(encoding="utf-8"))["history"]
            self.assertEqual(len(history), 2)
            self.assertEqual(history[0]["decisions"], previous["decisions"])
            self.assertEqual((Path(tmp) / history[0]["dataset_file"]).read_text(encoding="utf-8"), "legacy csv")

    def test_concurrent_exports_preserve_each_history_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, decisions = self.fixture(tmp)
            with ThreadPoolExecutor(max_workers=4) as executor:
                exports = list(executor.map(lambda _: apply_decisions(source, decisions, tmp, "body", "target"), range(4)))
            history = json.loads((Path(tmp) / "audit_log.json").read_text(encoding="utf-8"))["history"]
            self.assertEqual({entry["export_id"] for entry in history}, {entry["export_id"] for entry in exports})
            self.assertEqual(len(history), 4)
            for entry in history:
                self.assertTrue((Path(tmp) / entry["dataset_file"]).is_file())

    def test_audit_publish_failure_restores_previous_latest_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, decisions = self.fixture(tmp)
            apply_decisions(source, decisions, tmp, "body", "target")
            latest = {name: (Path(tmp) / name).read_bytes() for name in ("cleaned_dataset.csv", "audit_log.json")}
            self.fixture(tmp, "relabel", "new")
            original_replace = Path.replace
            def fail_audit(path, target):
                # The audit/CSV commit point is now the manifest replacement.
                if Path(target) == Path(tmp) / "current_export.json":
                    raise OSError("simulated audit publication failure")
                return original_replace(path, target)
            with patch.object(Path, "replace", fail_audit), self.assertRaises(OSError):
                apply_decisions(source, decisions, tmp, "body", "target")
            for name, content in latest.items():
                self.assertEqual((Path(tmp) / name).read_bytes(), content)

    def test_separate_processes_preserve_each_history_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, decisions = self.fixture(tmp)
            context = multiprocessing.get_context("spawn")
            workers = [context.Process(target=_export_from_process,
                                       args=(str(source), str(decisions), tmp)) for _ in range(3)]
            try:
                for worker in workers:
                    worker.start()
                for worker in workers:
                    worker.join(20)
                    self.assertEqual(worker.exitcode, 0)
                history = json.loads((Path(tmp) / "audit_log.json").read_text(encoding="utf-8"))["history"]
                self.assertEqual(len(history), 3)
                self.assertEqual(len({entry["export_id"] for entry in history}), 3)
                for entry in history:
                    self.assertEqual(len(load_csv(Path(tmp) / entry["dataset_file"], "body", "target")[1]), 1)
            finally:
                for worker in workers:
                    if worker.is_alive():
                        worker.terminate()
                        worker.join()

    def test_source_cannot_be_overwritten(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, decisions = self.fixture(tmp)
            source = Path(tmp) / "cleaned_dataset.csv"
            source.write_text('body,target\n"hello, world",pos\n', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "overwrite the original"):
                apply_decisions(source, decisions, tmp, "body", "target")


if __name__ == "__main__":
    unittest.main()
