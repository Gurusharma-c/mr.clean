import csv
import tempfile
import unittest
import random
from unittest.mock import patch
from types import SimpleNamespace
from collections import Counter
from itertools import product
from pathlib import Path

from mrclean import checks
from mrclean.health import health
from mrclean.ingestion import load_csv
from mrclean.pipeline import analyze
from mrclean.preprocessing import analysis_text, is_missing, normalize
from mrclean.similarity import _bounded_edit_similarity, _qgram_distance_lower_bound, edit_similarity, find_matches
from mrclean.transliteration import match_key


class TestLyricCells(unittest.TestCase):
    def test_missing_and_typed_values(self):
        from mrclean.evaluate import METHODS
        for value in (None, float("nan"), "", " \t", "\u200b", "\ufeff", [], "[]", " [ ] ",
                      "['', '  ', None]", "['', nan]", ["", " \n", None, float("nan")]):
            with self.subTest(value=value):
                self.assertTrue(is_missing(value))
                self.assertEqual(normalize(value), "")
                for method in METHODS.values():
                    self.assertFalse(method(value, value))
        for value in (0, False, "0", "False", [0], [False], "NaN", "null", "None",
                      "[Chorus]", "[not a Python list]", "ordinary English"):
            with self.subTest(value=value):
                self.assertFalse(is_missing(value))
        self.assertTrue(is_missing(" N/A ", null_markers=["n/a"]))
        self.assertFalse(is_missing("N/A"))
        for method in METHODS.values():
            self.assertTrue(method(0, 0))
            self.assertTrue(method(False, False))

    def test_safe_flat_lists_unicode_and_original_values(self):
        self.assertEqual(analysis_text("['வணக்கம்', 'Vanakkam', 'hello']"), "வணக்கம் Vanakkam hello")
        self.assertEqual(normalize("['  Enakku  ', 'PIDIKKUM']"), "enakku pidikkum")
        self.assertEqual(normalize("['கொ']"), normalize("கொ"))
        for unsafe in ("[__import__('os').getcwd()]", "['hello'", "[[]]", "[" * 300 + "]" * 300,
                       "['" + "x" * 65_536 + "']"):
            self.assertEqual(analysis_text(unsafe), unsafe)
            self.assertFalse(is_missing(unsafe))

    def test_typed_json_lists_keep_nan_missing_and_zero_false_valid(self):
        from mrclean.convert import to_csv
        with tempfile.TemporaryDirectory() as tmp:
            source, csv_path = Path(tmp) / 'values.json', Path(tmp) / 'values.csv'
            source.write_text('[{"text":[null,NaN],"label":false},{"text":[0],"label":0}]', encoding='utf-8')
            original = source.read_bytes()
            to_csv(source, csv_path)
            report = analyze(csv_path, 'text', 'label')
            self.assertEqual(report['missing_values'], [(1, 'text')])
            self.assertEqual(set(report['class_balance']), {'false', '0'})
            self.assertEqual(source.read_bytes(), original)

    def test_pipeline_missing_exclusion_metrics_and_raw_report(self):
        from mrclean.review import write_report
        rows = [
            ["[]", "[]", "sad", ""],
            ["['', '  ']", "[]", "happy", "B"],
            ["['வணக்கம்', 'hello']", "['தமிழ்']", "happy", "C"],
            ["['வணக்கம்', 'hello']", "['தமிழ்']", "sad", "D"],
        ]
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "lyrics.csv"
            with source.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream); writer.writerow(["text", "Tamil", "label", "Movie"]); writer.writerows(rows)
            original = source.read_bytes()
            report = analyze(source, "text", "label")
            summary = health(report, load_csv(source, "text", "label")[1], "text")
            self.assertEqual(report["exact_duplicates"], [[3, 4]])
            self.assertEqual([n for n, _ in report["label_conflicts"][0]], [3, 4])
            self.assertEqual(len(report["missing_values"]), 5)
            self.assertEqual(summary["label_conflicts"]["rows"], 2)
            self.assertEqual(summary["missing_text_records"], 2)
            self.assertEqual(sum(summary["script_distribution"].values()), 2)
            self.assertIsNone(summary["possible_leakage"])
            self.assertEqual(summary["duplicate_groups"], 1)
            self.assertEqual(summary["redundant_duplicate_rows"], 1)
            self.assertFalse(any(n in (1, 2) for g in report["similar_groups"] for n in g))
            write_report(source, Path(tmp) / "issues.csv", "text", "label", report=report)
            with (Path(tmp) / "issues.csv").open(encoding="utf-8-sig", newline="") as stream:
                issues = list(csv.DictReader(stream))
            self.assertEqual({r["text"] for r in issues if r["row"] == "3"}, {rows[2][0]})
            self.assertEqual(source.read_bytes(), original)


class TestSafeSimilarityBounds(unittest.TestCase):
    def test_qgram_bound_never_exceeds_full_distance(self):
        strings = [""] + ["".join(s) for size in range(1, 5) for s in product("aஅ", repeat=size)]
        def counts(value):
            text = "  " + value + " "
            return Counter(text[i:i + 3] for i in range(len(text) - 2))
        for a in strings:
            for b in strings:
                distance = round((1 - edit_similarity(a, b)) * max(len(a), len(b), 1))
                self.assertLessEqual(_qgram_distance_lower_bound(counts(a), counts(b)), distance, (a, b))

    def test_trimmed_long_strings_preserve_full_denominator(self):
        a = "அ" * 20_000 + "hello" + "x" * 20_000
        b = "அ" * 20_000 + "hallo" + "x" * 20_000
        self.assertEqual(_bounded_edit_similarity(a, b, .85), 1 - 1 / len(a))
        self.assertEqual(_bounded_edit_similarity(a, a, 1), 1)
        self.assertIsNone(_bounded_edit_similarity(a, b, 1))

    def test_repeated_lyric_prefix_does_not_lose_a_true_match(self):
        rng = random.Random(42)
        texts = ['alpha beta ' * 100 + ''.join(rng.choices('acefhijklmnpqrstuvwxz', k=120)) for _ in range(2)]
        expected = edit_similarity(*map(match_key, texts))
        self.assertGreaterEqual(expected, .85)
        pairs, groups, _ = find_matches([{'t': text} for text in texts], 't')
        self.assertEqual(pairs[0]['score'], round(expected, 3))
        self.assertEqual(groups, [[1, 2]])

    def test_exact_path_recall_against_full_distance(self):
        texts = ['This is a good movie', 'This is a good movi', 'This is not a good movie',
                 'Enaku romba pidikum', 'Enakku romba pidikkum', 'எனக்கு ரொம்ப பிடிக்கும்',
                 'a completely unrelated text', 'This is a good movie!']
        rows = [{'t': text} for text in texts]
        expected = {(i + 1, j + 1) for i in range(len(texts)) for j in range(i + 1, len(texts))
                    if normalize(texts[i]) != normalize(texts[j]) and edit_similarity(match_key(texts[i]), match_key(texts[j])) >= .85}
        pairs, _, _ = find_matches(rows, 't')
        self.assertEqual({tuple(pair['rows']) for pair in pairs}, expected)
        first = find_matches(rows, 't', use_minhash=True)
        second = find_matches(rows, 't', use_minhash=True)
        self.assertEqual(first[:2], second[:2])
        self.assertTrue({tuple(pair['rows']) for pair in first[0]} <= expected)

    def test_long_csv_cell_survives_loading(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'long.csv'
            value = 'தமிழ் ' * 30_000
            with source.open('w', encoding='utf-8', newline='') as stream:
                writer = csv.writer(stream); writer.writerow(['text', 'label']); writer.writerow([value, 'positive'])
            self.assertEqual(load_csv(source, 'text', 'label')[1][0]['text'], value)

    def test_model_is_cached_without_loading_real_weights(self):
        from mrclean import semantic
        loads = []
        class FakeModel:
            def __init__(self, name): loads.append(name)
            def encode(self, texts, batch_size): return [[1, 0] for _ in texts]
        semantic._model.cache_clear()
        try:
            with patch.dict('sys.modules', {'sentence_transformers': SimpleNamespace(SentenceTransformer=FakeModel)}):
                semantic.model_embed(['hello'])
                semantic.model_embed(['vanakkam'])
            self.assertEqual(loads, [semantic.MODEL])
        finally:
            semantic._model.cache_clear()


if __name__ == "__main__":
    unittest.main()
