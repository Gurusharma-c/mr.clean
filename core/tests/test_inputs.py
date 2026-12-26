import csv
import tempfile
import unittest
from unittest.mock import patch
from zipfile import BadZipFile
from pathlib import Path

from reportlab.platypus import SimpleDocTemplate

from mrclean.convert import to_csv
from mrclean.ingestion import load_csv
from mrclean.pdf_report import write_pdf


class TestCsvBoundaries(unittest.TestCase):
    def test_empty_csv_and_missing_columns(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.csv"
            path.write_bytes(b"")
            with self.assertRaisesRegex(ValueError, "Column 'text' not found"):
                load_csv(path, "text", "label")

            path.write_text("other,value\nx,y\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Column 'text' not found"):
                load_csv(path, "text", "label")

    def test_header_only_csv_is_a_valid_empty_dataset(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty_rows.csv"
            path.write_text("text,label\n", encoding="utf-8")
            self.assertEqual(load_csv(path, "text", "label"), (["text", "label"], []))

    def test_malformed_csv_and_extra_fields_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "malformed.csv"
            path.write_text('text,label\n"unfinished,pos\n', encoding="utf-8")
            with self.assertRaises(csv.Error):
                load_csv(path, "text", "label")

            path.write_text("text,label\nx,pos,extra\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "more values than the header"):
                load_csv(path, "text", "label")

    def test_duplicate_headers_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "duplicate_headers.csv"
            path.write_text("text,label,text\nfirst,pos,second\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate column names"):
                load_csv(path, "text", "label")

    def test_invalid_utf8_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "invalid_encoding.csv"
            path.write_bytes(b"text,label\n\xff,pos\n")
            with self.assertRaises(UnicodeDecodeError):
                load_csv(path, "text", "label")

    def test_large_csv_loads_all_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "large.csv"
            with path.open("w", encoding="utf-8", newline="") as output:
                output.write("text,label\n")
                for number in range(20000):
                    output.write(f"record {number},positive\n")
            columns, rows = load_csv(path, "text", "label")
            self.assertEqual(columns, ["text", "label"])
            self.assertEqual(len(rows), 20000)


class TestTabularConversions(unittest.TestCase):
    def test_non_zip_xlsx_is_a_format_error_without_changing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "bad.xlsx", Path(tmp) / "out.csv"
            source.write_bytes(b"not a zip archive")
            target.write_bytes(b"previous output")
            with self.assertRaisesRegex(ValueError, "Invalid XLSX archive") as error:
                to_csv(source, target)
            self.assertIsInstance(error.exception.__cause__, BadZipFile)
            self.assertEqual(source.read_bytes(), b"not a zip archive")
            self.assertEqual(target.read_bytes(), b"previous output")

    def test_unexpected_xlsx_programming_error_is_not_hidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            source, target = Path(tmp) / "bad.xlsx", Path(tmp) / "out.csv"
            source.write_bytes(b"not a zip archive")
            with patch("openpyxl.load_workbook", side_effect=RuntimeError("unexpected bug")):
                with self.assertRaisesRegex(RuntimeError, "unexpected bug"):
                    to_csv(source, target)
            self.assertFalse(target.exists())

    def test_lazy_xlsx_archive_failure_closes_workbook(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        book = SimpleNamespace(active=SimpleNamespace(iter_rows=Mock(side_effect=BadZipFile("CRC failure"))),
                               close=Mock())
        with tempfile.TemporaryDirectory() as tmp, patch("openpyxl.load_workbook", return_value=book):
            target = Path(tmp) / "out.csv"
            with self.assertRaisesRegex(ValueError, "Invalid XLSX archive: CRC failure"):
                to_csv(Path(tmp) / "bad.xlsx", target)
            book.close.assert_called_once()
            self.assertFalse(target.exists())

    def test_tsv_json_and_jsonl_conversion(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            cases = [
                ("data.tsv", "text\tlabel\nhello\tpos\n"),
                ("data.json", '[{"text":"hello","label":"pos"}]'),
                ("data.jsonl", '{"text":"hello","label":"pos"}\n'),
            ]
            for name, contents in cases:
                source, target = directory / name, directory / "out.csv"
                source.write_text(contents, encoding="utf-8")
                to_csv(source, target)
                self.assertEqual(load_csv(target, "text", "label")[1],
                                 [{"text": "hello", "label": "pos"}])

    def test_xlsx_conversion(self):
        from openpyxl import Workbook

        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            source, target = directory / "data.xlsx", directory / "out.csv"
            book = Workbook()
            sheet = book.active
            sheet.append(["text", "label"])
            sheet.append(["hello", "pos"])
            book.save(source)
            to_csv(source, target)
            self.assertEqual(load_csv(target, "text", "label")[1],
                             [{"text": "hello", "label": "pos"}])


class TestPdfBoundaries(unittest.TestCase):
    def test_generated_pdf_is_valid(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "quality.pdf"
            write_pdf({"total_records": 0}, path)
            self.assertTrue(path.read_bytes().startswith(b"%PDF"))

    def test_pdf_inputs_are_rejected_without_parsing_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            valid = directory / "valid.pdf"
            write_pdf({"total_records": 1}, valid)
            blank = directory / "blank.pdf"
            SimpleDocTemplate(str(blank)).build([])
            cases = [
                valid.read_bytes(),
                b"",
                b"not a PDF",
                blank.read_bytes(),
            ]
            for number, content in enumerate(cases):
                source, target = directory / f"case{number}.pdf", directory / f"out{number}.csv"
                source.write_bytes(content)
                with self.assertRaisesRegex(ValueError, "Unsupported file type: .pdf"):
                    to_csv(source, target)
