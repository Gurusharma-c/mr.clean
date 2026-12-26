"""Dependency-free tests of actual API function bodies, not HTTP integration.

FastAPI/SQLAlchemy integration remains covered separately in backend/tests.
Only route decoration and framework response construction are substituted.
"""
import ast
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Optional
from unittest.mock import patch

from mrclean import publication
from mrclean.ingestion import load_csv
from mrclean.pipeline import analyze
from mrclean.review import apply_decisions
from mrclean.splitting import leak_free_train


class HttpError(Exception):
    def __init__(self, status_code, detail):
        self.status_code, self.detail = status_code, detail


class TestApiPublicationBodies(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="mrclean-api-body-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = b"body,target,partition\nalpha,pos,train\nalpha,pos,test\n"
        (self.root / "data.csv").write_bytes(self.data)
        self.record = {"settings": {"text": "body", "label": "target", "split": "partition"},
                       "report": {"analysis": analyze(self.root / "data.csv", "body", "target", "partition")}}
        source = Path(__file__).parents[2] / "backend/app/main.py"
        tree = ast.parse(source.read_text(encoding="utf-8-sig"))
        names = {"save", "decide", "export_history", "download_export", "download",
                 "leakage_removals", "leak_free", "write_rows"}
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
        for function in functions:
            function.decorator_list = []
        self.ns = {"Path": Path, "Optional": Optional, "UploadFile": object,
                   "File": lambda *args, **kwargs: None, "Header": lambda *args, **kwargs: None,
                   "HTTPException": HttpError, "FileResponse": lambda path, **kw: path,
                   "JSONResponse": lambda data, **kw: data, "MAX_BYTES": 20 * 1024 * 1024,
                   "Response": lambda content, **kw: SimpleNamespace(body=content, **kw), "io": io,
                   "tempfile": tempfile, "apply_decisions": apply_decisions, "publication": publication,
                   "ready": lambda key: (self.root, self.record), "folder": lambda key: self.root,
                   "json": json, "re": re, "load_csv": load_csv, "leak_free_train": leak_free_train}
        import csv
        self.ns["csv"] = csv
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), "exec"), self.ns)

    def apply(self, key="retry", data=b"row,text,action,new_label\n1,alpha,remove,\n"):
        return self.ns["decide"]("dataset", SimpleNamespace(file=io.BytesIO(data)), request_id=key)

    def test_success_includes_receipt_and_same_key_retry_recovers_same_export(self):
        result = self.apply()
        self.assertEqual(result["status"], "applied")
        version = self.ns["download_export"]("dataset", result["export_id"], "decisions.csv")
        self.assertIn(b"1,alpha,remove", version.read_bytes())
        retry = self.apply()
        self.assertEqual(retry["export_id"], result["export_id"])
        self.assertTrue(retry["replayed"])
        self.assertEqual(len(self.ns["export_history"]("dataset")), 1)

    def test_receipt_write_failure_prevents_publication(self):
        original = publication.write_bytes
        def fail(path, content):
            if path.name == "decisions.csv":
                raise OSError("receipt failure")
            return original(path, content)
        with patch.object(publication, "write_bytes", fail), self.assertRaises(HttpError) as error:
            self.apply()
        self.assertEqual(error.exception.status_code, 400)
        self.assertEqual(publication.history(self.root), [])
        self.assertIsNone(publication.current(self.root)["csv"])

    def test_post_commit_receipt_alias_failure_returns_success_and_warning(self):
        original = Path.replace
        def fail(path, target):
            if Path(target) == self.root / "decisions.csv":
                raise OSError("receipt alias failure")
            return original(path, target)
        with patch.object(Path, "replace", fail):
            result = self.apply()
        self.assertEqual(result["status"], "applied")
        self.assertTrue(result["warnings"])
        self.assertTrue(publication.version_file(self.root, result["export_id"], "decisions.csv").is_file())
        self.assertEqual(self.apply()["export_id"], result["export_id"])
        self.assertEqual(len(publication.history(self.root)), 1)

    def test_post_commit_request_cleanup_failure_does_not_report_failed_export(self):
        original = tempfile.TemporaryDirectory
        class FailingCleanup:
            def __init__(self, *args, **kwargs):
                self.delegate = original(*args, **kwargs)
            def __enter__(self):
                return self.delegate.__enter__()
            def __exit__(self, *args):
                self.delegate.__exit__(*args)
                raise OSError("request cleanup failure")
        with patch.object(tempfile, "TemporaryDirectory", FailingCleanup):
            result = self.apply()
        self.assertEqual(result["status"], "applied")
        self.assertTrue(result["warnings"])
        self.assertEqual(publication.current(self.root)["entry"]["export_id"], result["export_id"])

    def test_latest_downloads_resolve_manifest_even_when_legacy_files_are_stale(self):
        result = self.apply()
        (self.root / "cleaned_dataset.csv").write_bytes(b"stale legacy CSV")
        (self.root / "audit_log.json").write_text("{}", encoding="utf-8")
        csv_path = self.ns["download"]("dataset", "cleaned_dataset.csv")
        audit = self.ns["download"]("dataset", "audit_log.json")
        self.assertEqual(csv_path.parent.name, result["export_id"])
        self.assertEqual(audit["export_id"], result["export_id"])
        self.assertEqual(csv_path.read_bytes().count(b"alpha"), 1)

    def test_incomplete_unpublished_version_cannot_be_downloaded(self):
        export_id = "a" * 32
        directory = self.root / "exports" / export_id
        directory.mkdir(parents=True)
        (directory / "cleaned_dataset.csv").write_bytes(b"incomplete")
        with self.assertRaises(HttpError) as error:
            self.ns["download_export"]("dataset", export_id, "cleaned_dataset.csv")
        self.assertEqual(error.exception.status_code, 404)

    def test_automatic_export_preserves_uncertain_similarity_candidates(self):
        data = ("body,target,partition\nthe ship arrived on time,pos,train\n"
                "the sip arrived on time,pos,test\n")
        (self.root / "data.csv").write_text(data, encoding="utf-8")
        report = analyze(self.root / "data.csv", "body", "target", "partition")
        self.assertTrue(report["similar_groups"])
        self.assertEqual(report["exact_duplicates"], [])
        self.record["report"]["analysis"] = report
        self.assertEqual(self.ns["leakage_removals"]("dataset"), {"rows": []})
        response = self.ns["leak_free"]("dataset")
        import csv
        self.assertEqual(len(list(csv.DictReader(io.StringIO(response.body.decode("utf-8"))))), 2)

    def test_automatic_export_removes_only_confirmed_exact_non_test_rows(self):
        self.assertEqual(self.ns["leakage_removals"]("dataset"), {"rows": [1]})
        response = self.ns["leak_free"]("dataset")
        import csv
        self.assertEqual(list(csv.DictReader(io.StringIO(response.body.decode("utf-8"))))[0]["partition"], "test")

    def test_overlapping_leak_free_responses_keep_independent_content(self):
        import csv
        source = self.root / "data.csv"
        original = source.read_bytes()
        legacy = self.root / "leak_free_dataset.csv"
        legacy.write_bytes(b"existing download must remain untouched")
        before = {p.name for p in self.root.iterdir()}
        # Construct both responses before consuming either response body.
        selected_test = self.ns["leak_free"]("dataset", "test")
        selected_train = self.ns["leak_free"]("dataset", "train")
        rows = lambda response: list(csv.DictReader(io.StringIO(response.body.decode("utf-8"))))
        self.assertEqual([r["partition"] for r in rows(selected_test)], ["test"])
        self.assertEqual([r["partition"] for r in rows(selected_train)], ["train", "test"])
        self.assertEqual(selected_test.media_type, "text/csv")
        self.assertIn('filename="leak_free_dataset.csv"', selected_test.headers["Content-Disposition"])
        self.assertEqual(source.read_bytes(), original)
        self.assertEqual(legacy.read_bytes(), b"existing download must remain untouched")
        self.assertEqual({p.name for p in self.root.iterdir()}, before)

    def test_mixed_split_export_preserves_every_non_training_record(self):
        import csv
        splits = ["test", "train", "training", "validation", "dev", "unknown", "", ""]
        source = self.root / "data.csv"
        with source.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["body", "target", "partition", "identity"])
            writer.writerows(["alpha", "pos", split, number] for number, split in enumerate(splits, 1))
        original = source.read_bytes()
        self.record["report"]["analysis"] = analyze(source, "body", "target", "partition")
        self.assertEqual(self.ns["leakage_removals"]("dataset"), {"rows": [2, 3]})
        response = self.ns["leak_free"]("dataset")
        rows = list(csv.DictReader(io.StringIO(response.body.decode("utf-8"))))
        self.assertEqual([r["identity"] for r in rows], ["1", "4", "5", "6", "7", "8"])
        self.assertEqual(source.read_bytes(), original)

    def test_api_lock_release_failure_reports_committed_result_and_retry(self):
        from test_phase12 import failed_unlock
        with failed_unlock():
            result = self.apply("unlock-api")
        self.assertEqual(result["status"], "applied")
        self.assertTrue(any("lock cleanup" in warning for warning in result["warnings"]))
        self.assertEqual(self.apply("unlock-api")["export_id"], result["export_id"])
        self.assertEqual(len(publication.history(self.root)), 1)

    def test_api_uncertain_result_is_explicit_and_keeps_retry_identity(self):
        with patch.dict(self.ns, {"apply_decisions": lambda *a, **kw: (_ for _ in ()).throw(
                publication.PublicationUncertainError("a" * 32, kw["request_id"], "manifest unavailable"))}):
            result = self.apply("uncertain-api")
        self.assertEqual(result["status"], "uncertain")
        self.assertEqual(result["request_id"], "uncertain-api")
        self.assertIn("same retry key", result["detail"])

    def test_request_cleanup_cannot_mask_an_uncertain_publication(self):
        original = tempfile.TemporaryDirectory
        class FailingCleanup:
            def __init__(self, *args, **kwargs):
                self.delegate = original(*args, **kwargs)
            def __enter__(self):
                return self.delegate.__enter__()
            def __exit__(self, *args):
                self.delegate.__exit__(*args)
                raise OSError("request cleanup failure")
        def uncertain(*args, **kwargs):
            raise publication.PublicationUncertainError("a" * 32, kwargs["request_id"], "manifest unavailable")
        with patch.object(tempfile, "TemporaryDirectory", FailingCleanup), \
                patch.dict(self.ns, {"apply_decisions": uncertain}):
            result = self.apply("uncertain-with-cleanup")
        self.assertEqual(result["status"], "uncertain")
        self.assertEqual(result["request_id"], "uncertain-with-cleanup")
        self.assertIn("request cleanup failure", result["detail"])


if __name__ == "__main__":
    unittest.main()
