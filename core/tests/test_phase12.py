import csv
import json
import multiprocessing
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from mrclean import publication
from mrclean.review import apply_decisions, recover_exports
from mrclean.splitting import leak_free_train


def _legacy_reader(directory, results):
    results.put(publication.current(directory)["entry"]["export_id"])


class TestLegacyManifest(unittest.TestCase):
    def fixture(self, root):
        export_id = "a" * 32
        version = root / "exports" / export_id
        version.mkdir(parents=True)
        entry = {"export_id": export_id, "applied_at": "before", "decisions": []}
        (version / "cleaned_dataset.csv").write_bytes(b"body,target\nalpha,pos\n")
        (version / "audit_log.json").write_text(json.dumps(entry), encoding="utf-8")
        (root / "audit_log.json").write_text(json.dumps({**entry, "history": [entry]}), encoding="utf-8")
        return export_id, version

    def test_versioned_without_staging_repeated_and_concurrent_initialization(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            export_id, version = self.fixture(root)
            saved = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertFalse((root / publication.PENDING).exists())
            with ThreadPoolExecutor(max_workers=4) as executor:
                states = list(executor.map(lambda _: publication.current(root), range(4)))
            states.append(publication.current(root))
            self.assertEqual({s["entry"]["export_id"] for s in states}, {export_id})
            self.assertEqual(len(publication.history(root)), 1)
            self.assertTrue((root / publication.MANIFEST).is_file())
            self.assertEqual(list((root / "exports").iterdir()), [version])
            self.assertTrue(all(p.read_bytes() == data for p, data in saved.items()))

    def test_unversioned_initialization_remains_repeatable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = b"body,target\nalpha,pos\n"
            (root / "cleaned_dataset.csv").write_bytes(data)
            (root / "audit_log.json").write_text('{"applied_at":"before","decisions":[]}', encoding="utf-8")
            first, second = publication.current(root), publication.current(root)
            self.assertEqual(first["entry"]["export_id"], second["entry"]["export_id"])
            self.assertEqual(first["csv"].read_bytes(), data)
            self.assertEqual(len(publication.history(root)), 1)

    def test_versioned_initialization_across_processes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            export_id, version = self.fixture(root)
            saved = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            context = multiprocessing.get_context("spawn")
            results = context.Queue()
            processes = [context.Process(target=_legacy_reader, args=(root, results)) for _ in range(3)]
            try:
                for process in processes:
                    process.start()
                for process in processes:
                    process.join(15)
                    self.assertEqual(process.exitcode, 0)
                self.assertEqual([results.get(timeout=5) for _ in processes], [export_id] * 3)
            finally:
                for process in processes:
                    if process.is_alive():
                        process.terminate()
                        process.join()
                results.close()
                results.join_thread()
            self.assertEqual(len(publication.history(root)), 1)
            self.assertEqual(list((root / "exports").iterdir()), [version])
            self.assertTrue(all(p.read_bytes() == data for p, data in saved.items()))

    def test_invalid_unversioned_csv_never_gets_a_manifest(self):
        for data in (b"", b'body,target\n"unfinished'):
            with self.subTest(data=data), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                csv_path = root / "cleaned_dataset.csv"
                csv_path.write_bytes(data)
                audit = root / "audit_log.json"
                audit.write_text('{"applied_at":"before","decisions":[]}', encoding="utf-8")
                saved_audit = audit.read_bytes()
                with self.assertRaises((ValueError, csv.Error)):
                    publication.current(root)
                self.assertFalse((root / publication.MANIFEST).exists())
                self.assertEqual(csv_path.read_bytes(), data)
                self.assertEqual(audit.read_bytes(), saved_audit)

    def test_invalid_or_incomplete_version_never_gets_a_manifest(self):
        for failure in ("missing csv", "missing audit", "invalid audit", "wrong audit", "invalid csv"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                _, version = self.fixture(root)
                if failure == "missing csv":
                    (version / "cleaned_dataset.csv").unlink()
                elif failure == "missing audit":
                    (version / "audit_log.json").unlink()
                elif failure == "invalid audit":
                    (version / "audit_log.json").write_text("{", encoding="utf-8")
                elif failure == "wrong audit":
                    (version / "audit_log.json").write_text('{"export_id":"wrong"}', encoding="utf-8")
                else:
                    (version / "cleaned_dataset.csv").write_bytes(b'body,target\n"unfinished')
                saved = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
                with self.assertRaises((ValueError, FileNotFoundError, csv.Error)):
                    publication.current(root)
                self.assertFalse((root / publication.MANIFEST).exists())
                self.assertTrue(all(p.read_bytes() == data for p, data in saved.items()))


def failed_unlock():
    """Exercise the real platform lock; fail only its release, before OS close."""
    if os.name == "nt":
        import msvcrt
        original = msvcrt.locking
        def locking(fd, mode, length):
            if mode == msvcrt.LK_UNLCK:
                raise OSError("injected unlock failure")
            return original(fd, mode, length)
        return patch.object(msvcrt, "locking", locking)
    import fcntl
    original = fcntl.flock
    def locking(fd, mode):
        if mode == fcntl.LOCK_UN:
            raise OSError("injected unlock failure")
        return original(fd, mode)
    return patch.object(fcntl, "flock", locking)


class TestLockOutcome(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source, self.choices = self.root / "source.csv", self.root / "choices.csv"
        self.source.write_bytes(b"body,target\nalpha,pos\nbeta,neg\n")
        self.choices.write_bytes(b"row,text,action,new_label\n1,alpha,remove,\n")

    def apply(self, key):
        return apply_decisions(self.source, self.choices, self.root, "body", "target", request_id=key)

    def test_successful_release_preserves_normal_result(self):
        result = self.apply("normal")
        self.assertEqual(result["export_id"], publication.current(self.root)["entry"]["export_id"])
        self.assertFalse(result.get("warnings"))

    def test_committed_unlock_failure_returns_id_warning_and_idempotent_retry(self):
        prior = self.apply("prior")
        saved = {p: p.read_bytes() for p in (self.root / "exports" / prior["export_id"]).iterdir()}
        with failed_unlock():
            result = self.apply("unlock")
        self.assertTrue(any("lock cleanup" in warning for warning in result["warnings"]))
        self.assertEqual(result["export_id"], publication.current(self.root)["entry"]["export_id"])
        self.assertEqual(self.apply("unlock")["export_id"], result["export_id"])
        self.assertEqual(len(publication.history(self.root)), 2)
        self.assertTrue(all(p.read_bytes() == data for p, data in saved.items()))
        # The failed explicit unlock did not leave the file locked after close.
        with publication.export_lock(self.root):
            pass

    def test_publication_failure_and_unlock_failure_preserve_previous_export(self):
        prior = self.apply("prior")
        saved = {p: p.read_bytes() for p in (self.root / "exports" / prior["export_id"]).iterdir()}
        with failed_unlock(), patch.object(publication, "_publish_manifest", side_effect=OSError("publish failed")):
            with self.assertRaisesRegex(publication.LockReleaseError, "publish failed.*unlock failure"):
                self.apply("failed")
        recover_exports(self.root)
        self.assertEqual(publication.current(self.root)["entry"]["export_id"], prior["export_id"])
        self.assertEqual(len(publication.history(self.root)), 1)
        self.assertTrue(all(p.read_bytes() == data for p, data in saved.items()))

    def test_unreadable_confirmation_reports_uncertain_and_retry_recovers(self):
        original = publication._publish_manifest
        real_manifest = publication._manifest
        replaced = [False]
        def publish_then_fail(*args):
            original(*args)
            replaced[0] = True
            raise OSError("error after replacement")
        def unavailable(directory):
            if replaced[0]:
                raise PermissionError("confirmation temporarily unavailable")
            return real_manifest(directory)
        with patch.object(publication, "_publish_manifest", publish_then_fail), \
                patch.object(publication, "_manifest", unavailable), failed_unlock():
            with self.assertRaises(publication.PublicationUncertainError) as error:
                self.apply("uncertain")
        self.assertEqual(error.exception.request_id, "uncertain")
        self.assertIn("uncertain", str(error.exception))
        self.assertIn("lock cleanup", str(error.exception))
        retry = self.apply("uncertain")
        self.assertEqual(retry["export_id"], error.exception.export_id)
        self.assertTrue(retry["replayed"])
        self.assertEqual(len(publication.history(self.root)), 1)


class TestTrainingOnlyPolicy(unittest.TestCase):
    def test_pair_policy_and_alias_normalization(self):
        for split, expected in (("train", [2]), ("training", [2]), (" TRAINING ", [2]),
                                ("validation", []), ("dev", []), ("development", []),
                                ("unknown", []), ("", []), (None, []), (float("nan"), []),
                                (0, []), (False, []), ("test", [])):
            with self.subTest(split=split):
                rows = [{"split": " TeSt "}, {"split": split}]
                self.assertEqual(leak_free_train(rows, [[1, 2]], "split"), expected)

    def test_multi_record_group_and_group_without_selected_test(self):
        rows = [{"split": v} for v in ("test", "train", "validation", "unknown", "", None, "training", "dev")]
        self.assertEqual(leak_free_train(rows, [list(range(1, 9))], "split"), [2, 7])
        self.assertEqual(leak_free_train(rows, [[2, 3, 7]], "split"), [])
        self.assertEqual(leak_free_train(rows, [[2, 7]], "split", "train"), [7])
        self.assertEqual(leak_free_train(rows, [[2, 2]], "split", "train"), [])


if __name__ == "__main__":
    unittest.main()
