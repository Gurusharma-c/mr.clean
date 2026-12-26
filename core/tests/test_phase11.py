import csv
import hashlib
import json
import multiprocessing
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from mrclean import publication
from mrclean.convert import to_csv
from mrclean.ingestion import load_csv
from mrclean.pipeline import analyze
from mrclean.review import apply_decisions, recover_exports
from mrclean.similarity import find_matches, numbers
from mrclean.splitting import leak_free_train


def _process_export(source, choices, directory, key):
    apply_decisions(source, choices, directory, "body", "target", request_id=key)


def _interrupt_export(source, choices, directory):
    def terminate(*args):
        os._exit(23)
    publication._publish_manifest = terminate
    apply_decisions(source, choices, directory, "body", "target", request_id="interrupted")


class TestPublication(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="mrclean-phase11-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "source.csv"
        self.source.write_text('body,target,extra\nalpha,pos,"line one\nline two"\nbeta,neg,x\n',
                               encoding="utf-8", newline="")
        self.original = self.source.read_bytes()
        self.choices = self.root / "choices.csv"
        self.choose("remove")
        self.first = self.export("first")

    def choose(self, action, label=""):
        self.choices.write_text("row,text,action,new_label\n1,alpha," + action + "," + label + "\n",
                                encoding="utf-8")

    def export(self, key=None):
        return apply_decisions(self.source, self.choices, self.root, "body", "target", request_id=key)

    def assert_unchanged_publication(self):
        current = publication.current(self.root)
        self.assertEqual(current["entry"]["export_id"], self.first["export_id"])
        self.assertEqual(hashlib.sha256(current["csv"].read_bytes()).hexdigest(), self.first["dataset_sha256"])
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(len(publication.history(self.root)), 1)

    def test_readers_see_only_complete_matching_versions(self):
        stopped = threading.Event()
        count = [0]
        def reader():
            while not stopped.is_set():
                state = publication.current(self.root)
                self.assertEqual(state["entry"]["export_id"], state["audit"]["export_id"])
                self.assertEqual(hashlib.sha256(state["csv"].read_bytes()).hexdigest(),
                                 state["audit"]["dataset_sha256"])
                count[0] += 1
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(reader)
            try:
                for i in range(5):
                    self.choose("relabel", "target" + str(i))
                    self.export("reader-" + str(i))
            finally:
                stopped.set()
            future.result(timeout=10)
        self.assertGreater(count[0], 0)
        self.assertEqual(len(publication.history(self.root)), 6)

    def test_writing_csv_failure_is_unpublished_and_cleaned(self):
        self.choose("relabel", "new")
        original = csv.DictWriter.writerow
        def fail(writer, row):
            if row.get("body") == "alpha":
                raise OSError("CSV failure")
            return original(writer, row)
        with patch.object(csv.DictWriter, "writerow", fail), self.assertRaisesRegex(OSError, "CSV failure"):
            self.export("failed")
        self.assert_unchanged_publication()
        self.assertEqual(list((self.root / publication.PENDING).iterdir()), [])
        self.assertEqual(len(list((self.root / "exports").iterdir())), 1)

    def test_writing_audit_or_receipt_failure_is_unpublished(self):
        self.choose("relabel", "new")
        real_write = publication.write_bytes
        for name in ("audit_log.json", "decisions.csv"):
            def fail(path, content):
                if path.name == name and path.parent.parent.name == publication.PENDING:
                    raise OSError("staged " + name)
                return real_write(path, content)
            with self.subTest(name=name), patch.object(publication, "write_bytes", fail):
                with self.assertRaisesRegex(OSError, "staged"):
                    self.export("failed-" + name)
            self.assert_unchanged_publication()
            self.assertEqual(list((self.root / publication.PENDING).iterdir()), [])
            self.assertEqual(len(list((self.root / "exports").iterdir())), 1)

    def test_manifest_failure_and_interruption_preserve_prior_versions(self):
        self.choose("relabel", "new")
        before = (self.root / publication.MANIFEST).read_bytes()
        for failure in (OSError("manifest failure"), SystemExit("interrupted")):
            with self.subTest(failure=type(failure).__name__):
                with patch.object(publication, "_publish_manifest", side_effect=failure):
                    with self.assertRaises(type(failure)):
                        self.export("failed")
                self.assertEqual((self.root / publication.MANIFEST).read_bytes(), before)
                self.assert_unchanged_publication()
                self.assertEqual(len(list((self.root / "exports").iterdir())), 1)

    def test_manifest_replace_failure_cleans_staged_manifest(self):
        self.choose("relabel", "new")
        original = Path.replace
        def fail(path, target):
            if Path(target) == self.root / publication.MANIFEST:
                raise OSError("replacement failed")
            return original(path, target)
        with patch.object(Path, "replace", fail), self.assertRaisesRegex(OSError, "replacement"):
            self.export("failed")
        self.assert_unchanged_publication()
        self.assertEqual(list((self.root / publication.PENDING).iterdir()), [])

    def test_error_observed_after_manifest_commit_does_not_report_failure(self):
        self.choose("relabel", "new")
        original = publication._publish_manifest
        def publish_then_fail(*args):
            original(*args)
            raise OSError("error after replacement")
        with patch.object(publication, "_publish_manifest", publish_then_fail):
            exported = self.export("committed")
        self.assertEqual(publication.current(self.root)["entry"]["export_id"], exported["export_id"])
        self.assertEqual(self.export("committed")["export_id"], exported["export_id"])

    def test_cleanup_failure_is_reported_and_recoverable(self):
        self.choose("relabel", "new")
        with patch.object(publication, "_publish_manifest", side_effect=OSError("publish failure")), \
                patch.object(publication.shutil, "rmtree", side_effect=PermissionError("cleanup denied")):
            with self.assertRaisesRegex(OSError, "not published.*cleanup failed"):
                self.export("failed")
        self.assert_unchanged_publication()
        orphan = next(path for path in (self.root / "exports").iterdir()
                      if path.name != self.first["export_id"])
        with self.assertRaises(FileNotFoundError):
            publication.version_file(self.root, orphan.name, "cleaned_dataset.csv")
        recover_exports(self.root)
        self.assertFalse(orphan.exists())
        self.assert_unchanged_publication()

    def test_recovery_never_deletes_unmarked_or_published_versions(self):
        manual = self.root / "exports" / "manual-completed"
        manual.mkdir()
        (manual / "user.csv").write_bytes(b"keep me")
        pending = self.root / publication.PENDING / "user-dataset.csv"
        pending.write_bytes(b"keep this too")
        recover_exports(self.root)
        self.assertEqual((manual / "user.csv").read_bytes(), b"keep me")
        self.assertEqual(pending.read_bytes(), b"keep this too")
        self.assert_unchanged_publication()

    def test_real_process_interruption_is_recovered_without_deleting_history(self):
        self.choose("relabel", "new")
        context = multiprocessing.get_context("spawn")
        worker = context.Process(target=_interrupt_export,
                                 args=(str(self.source), str(self.choices), str(self.root)))
        worker.start()
        worker.join(15)
        if worker.is_alive():
            worker.terminate()
            worker.join()
            self.fail("Interrupted writer did not exit")
        self.assertEqual(worker.exitcode, 23)
        self.assert_unchanged_publication()
        recover_exports(self.root)
        self.assertEqual(len(list((self.root / "exports").iterdir())), 1)
        self.assert_unchanged_publication()

    def test_concurrent_processes_publish_distinct_decisions(self):
        context = multiprocessing.get_context("spawn")
        workers = []
        for i in range(3):
            choices = self.root / ("decisions-" + str(i) + ".csv")
            choices.write_text("row,text,action,new_label\n1,alpha,relabel,label" + str(i) + "\n",
                               encoding="utf-8")
            workers.append(context.Process(target=_process_export,
                           args=(str(self.source), str(choices), str(self.root), "process-" + str(i))))
        try:
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(15)
                self.assertEqual(worker.exitcode, 0)
        finally:
            for worker in workers:
                if worker.is_alive():
                    worker.terminate()
                    worker.join()
        entries = publication.history(self.root)
        self.assertEqual(len(entries), 4)
        for entry in entries:
            csv_path = publication.version_file(self.root, entry["export_id"], "cleaned_dataset.csv")
            audit = json.loads(publication.version_file(self.root, entry["export_id"], "audit_log.json").read_text())
            self.assertEqual(hashlib.sha256(csv_path.read_bytes()).hexdigest(), audit["dataset_sha256"])

    def test_legacy_alias_failures_are_ancillary_after_commit(self):
        self.choose("relabel", "new")
        original = Path.replace
        for name in ("decisions.csv", "audit_log.json", "cleaned_dataset.csv"):
            def fail(path, target):
                if Path(target) == self.root / name:
                    raise OSError("compatibility alias failure")
                return original(path, target)
            with self.subTest(name=name), patch.object(Path, "replace", fail):
                entry = self.export("alias-" + name)
            self.assertTrue(entry["warnings"])
            self.assertEqual(publication.current(self.root)["entry"]["export_id"], entry["export_id"])
            self.assertEqual(publication.version_file(self.root, entry["export_id"], "decisions.csv").read_bytes(),
                             self.choices.read_bytes())

    def test_retry_is_idempotent_and_does_not_revert_a_newer_export(self):
        self.assertEqual(self.export("first")["export_id"], self.first["export_id"])
        self.assertTrue(self.export("first")["replayed"])
        self.choose("relabel", "new")
        newer = self.export("newer")
        self.choose("remove")
        self.assertEqual(self.export("first")["export_id"], self.first["export_id"])
        self.assertEqual(publication.current(self.root)["entry"]["export_id"], newer["export_id"])
        self.assertEqual(len(publication.history(self.root)), 2)

    def test_retry_key_cannot_be_reused_for_different_decisions(self):
        self.choose("relabel", "new")
        with self.assertRaisesRegex(ValueError, "different decisions"):
            self.export("first")
        self.assert_unchanged_publication()

    def test_legacy_reads_use_an_immutable_archive_before_serving(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            previous = {"source": "legacy", "source_sha256": "old", "applied_at": "before",
                        "decisions": []}
            csv = b"body,target\nlegacy,pos\n"
            (root / "cleaned_dataset.csv").write_bytes(csv)
            (root / "audit_log.json").write_text(json.dumps(previous), encoding="utf-8")
            with ThreadPoolExecutor(max_workers=3) as executor:
                states = list(executor.map(lambda _: publication.current(root), range(3)))
            self.assertEqual(len({state["entry"]["export_id"] for state in states}), 1)
            for state in states:
                self.assertNotEqual(state["csv"], root / "cleaned_dataset.csv")
                self.assertEqual(state["csv"].read_bytes(), csv)
            self.assertEqual(json.loads((root / "audit_log.json").read_text()), previous)


class TestNumbersAndTypes(unittest.TestCase):
    def test_signed_numeric_guards(self):
        for a, b in (("-5", "5"), ("-5", "+5"), ("-5", "-6"), ("-.5", ".5"),
                     ("−5", "5"), ("-5.1", "-5.2"), ("12345678901234567890123456781", "12345678901234567890123456782")):
            with self.subTest(a=a, b=b):
                self.assertNotEqual(numbers(a), numbers(b))
                rows = [{"body": "temperature is " + a + " degrees today"},
                        {"body": "temperature is " + b + " degrees today"}]
                self.assertEqual(find_matches(rows, "body")[1], [])

    def test_equivalent_numeric_formatting_without_rounding(self):
        for a, b in (("5", "+5"), ("5.0", "05.000"), ("1000", "1,000"),
                     ("0.5", ".50"), ("-0.50", "−.5"), ("5000", "5e3"), ("-0", "0")):
            with self.subTest(a=a, b=b):
                self.assertEqual(numbers(a), numbers(b))
        self.assertNotEqual(numbers("1,5"), numbers("15"))
        self.assertNotEqual(numbers("1,5"), numbers("1.5"))
        self.assertLess(len(numbers("1e1000000")[0]), 30)

    def test_numbers_embedded_in_supported_language_text(self):
        for template in ("temperature is {} today", "indru veppam {} irukku", "இன்று வெப்பம் {} உள்ளது"):
            with self.subTest(template=template):
                self.assertNotEqual(numbers(template.format("-5")), numbers(template.format("5")))
                self.assertEqual(numbers(template.format("-5.00")), numbers(template.format("-05")))

    def test_reordering_numeric_values_is_not_silently_equivalent(self):
        first, second = "the value ranges from 5 to 10 today", "the value ranges from 10 to 5 today"
        self.assertNotEqual(numbers(first), numbers(second))
        pairs, groups, _ = find_matches([{"body": first}, {"body": second}], "body")
        self.assertEqual(groups, [])
        self.assertTrue(pairs[0]["number_warning"])

    def test_typed_zero_false_and_missing_values_do_not_crash_similarity(self):
        for a, b in ((0, "0!"), (False, "False!"), (12, "12!"), (True, "True!")):
            with self.subTest(a=a):
                self.assertEqual(find_matches([{"body": a}, {"body": b}], "body")[1], [[1, 2]])
        rows = [{"body": value} for value in (None, float("nan"), "", " ", 0, False)]
        self.assertEqual(find_matches(rows, "body")[1], [])

    def test_signed_candidates_cannot_become_automatic_leakage_groups(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "data.csv"
            source.write_text("body,target,partition\ntemperature is -5 degrees today,cold,train\n"
                              "temperature is 5 degrees today,warm,test\n", encoding="utf-8")
            report = analyze(source, "body", "target", "partition")
            self.assertEqual(report["similar_groups"], [])
            self.assertTrue(report["similar_pairs"][0]["number_warning"])
            rows = load_csv(source, "body", "target")[1]
            self.assertEqual(leak_free_train(rows, report["exact_duplicates"], "partition"), [])


class TestTsvDialect(unittest.TestCase):
    def test_quoted_tabs_quotes_multiline_and_simple_tsv(self):
        cases = [('"hello\tworld"\tpos\n', "hello\tworld"),
                 ('"say ""hello"""\tpos\n', 'say "hello"'),
                 ('"line one\nline two"\tpos\n', "line one\nline two"),
                 ('hello\tpos\n', "hello")]
        with tempfile.TemporaryDirectory() as temporary:
            source, target = Path(temporary) / "input.tsv", Path(temporary) / "data.csv"
            for data, expected in cases:
                with self.subTest(data=data):
                    source.write_text("Body\tTarget\n" + data, encoding="utf-8", newline="")
                    original = source.read_bytes()
                    to_csv(source, target)
                    columns, rows = load_csv(target, "Body", "Target")
                    self.assertEqual(columns, ["Body", "Target"])
                    self.assertEqual(rows, [{"Body": expected, "Target": "pos"}])
                    self.assertEqual(source.read_bytes(), original)

    def test_malformed_quoted_tsv_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "input.tsv"
            source.write_text('Body\tTarget\n"unfinished\tpos\n', encoding="utf-8")
            with self.assertRaises(csv.Error):
                to_csv(source, Path(temporary) / "data.csv")


if __name__ == "__main__":
    unittest.main()
