import unittest
import tempfile
from pathlib import Path

from mrclean.similarity import find_matches
from mrclean.minhash import LSHIndex
from mrclean.impact import impact


class TestMinHash(unittest.TestCase):
    def test_finds_near_duplicate(self):
        rows = [{"t": "intha padam romba nalla irukku nanba"},
                {"t": "intha padam romba nalla irukku nanbaa"},
                {"t": "completely different sentence here"}]
        self.assertEqual(find_matches(rows, "t", use_minhash=True)[1], [[1, 2]])

    def test_collision_heavy_buckets_return_each_candidate_once(self):
        index = LSHIndex()
        grams = {f"common-{i:04d}" for i in range(128)}
        self.assertEqual(index.query_and_add(grams, 0), set())
        self.assertEqual(index.query_and_add(grams, 1), {0})
        self.assertEqual(index.query_and_add(grams, 2), {0, 1})

    def test_collision_heavy_texts_keep_all_candidate_pairs(self):
        rows = [{"t": f"common repeated phrase {i:04d}"} for i in range(32)]
        pairs, groups, stats = find_matches(rows, "t", use_minhash=True)
        all_pairs = len(rows) * (len(rows) - 1) // 2
        self.assertEqual(stats["comparisons"], all_pairs)
        self.assertEqual(len(pairs), all_pairs)
        self.assertEqual(len({tuple(pair["rows"]) for pair in pairs}), all_pairs)
        self.assertEqual(groups, [])


class TestSemanticIndex(unittest.TestCase):
    def test_faiss_search_with_fake_vectors(self):
        from mrclean.semantic import semantic_pairs
        fake = lambda texts: [[1, 0], [0.99, 0.1], [0, 1]]
        self.assertEqual(semantic_pairs(["a", "b", "c"], embed=fake)[0]["rows"], [1, 2])

    def test_empty_and_invalid_texts_skip_embedding(self):
        from mrclean.semantic import semantic_pairs
        embed = lambda texts: self.fail("Embedding should not run without valid text")
        self.assertEqual(semantic_pairs([], embed=embed), [])
        self.assertEqual(semantic_pairs([None, "", "  ", 42], embed=embed), [])

    def test_invalid_texts_are_skipped_and_row_numbers_preserved(self):
        from mrclean.semantic import semantic_pairs
        embedded = []

        def fake(texts):
            embedded.extend(texts)
            return [[1, 0], [0.99, 0.1]]

        result = semantic_pairs([None, "", "good one", 42, "good two"], embed=fake)
        self.assertEqual(embedded, ["good one", "good two"])
        self.assertEqual(result[0]["rows"], [3, 5])

    def test_mixed_language_text_is_embedded(self):
        from mrclean.semantic import semantic_pairs
        texts = ["தமிழ் உரை", "Tanglish text", "English sentence"]
        embedded = []

        def fake(values):
            embedded.extend(values)
            return [[1, 0], [0.99, 0.1], [0, 1]]

        result = semantic_pairs(texts, embed=fake)
        self.assertEqual(embedded, texts)
        self.assertEqual(result[0]["rows"], [1, 2])

    def test_large_semantic_input_runs_with_fake_embeddings(self):
        from mrclean.semantic import semantic_pairs
        texts = [f"record {i}" for i in range(512)]
        result = semantic_pairs(texts, top_k=1,
                                embed=lambda values: [[1.0, 0.0] for _ in values])
        self.assertTrue(result)
        self.assertTrue(all(1 <= row <= len(texts) for pair in result for row in pair["rows"]))


class TestNoChaining(unittest.TestCase):
    def test_chain_does_not_merge_into_one_group(self):
        rows = [{"t": "mayonisaruhevalinu"}, {"t": "lanonisaruhevalinu"}, {"t": "lanonisaruhevaliro"}]
        pairs, groups, _ = find_matches(rows, "t")
        self.assertEqual(len(pairs), 2)       # A~B and B~C are both reported
        self.assertEqual(groups, [[1, 2]])    # but C is not pulled into A's group


class TestNumbers(unittest.TestCase):
    def test_different_numbers_are_not_grouped(self):
        rows = [{"t": "734 k likes reached aairuku"}, {"t": "697 k likes reached aairuku"}]
        pairs, groups, _ = find_matches(rows, "t")
        self.assertEqual(groups, [])
        self.assertTrue(pairs[0]["number_warning"])


class TestImpactValidation(unittest.TestCase):
    def write_csv(self, directory, name, data):
        path = directory / name
        path.write_text(data, encoding="utf-8")
        return path

    def test_empty_training_data_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original = self.write_csv(directory, "original.csv",
                                      "text,label\nhello,pos\nworld,neg\n")
            cleaned = self.write_csv(directory, "cleaned.csv", "text,label\n")
            test = self.write_csv(directory, "test.csv",
                                  "text,label\nnew,pos\n")
            with self.assertRaisesRegex(ValueError, "(?i)cleaned training data is empty"):
                impact(original, cleaned, test, "text", "label")

    def test_one_class_training_data_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original = self.write_csv(directory, "original.csv",
                                      "text,label\nhello,pos\nworld,pos\n")
            cleaned = self.write_csv(directory, "cleaned.csv",
                                     "text,label\nhello,pos\nworld,pos\n")
            test = self.write_csv(directory, "test.csv",
                                  "text,label\nnew,pos\n")
            with self.assertRaisesRegex(ValueError, "fewer than two classes"):
                impact(original, cleaned, test, "text", "label")

    def test_missing_training_text_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original = self.write_csv(directory, "original.csv",
                                      "text,label\n,pos\nworld,neg\n")
            cleaned = self.write_csv(directory, "cleaned.csv",
                                     "text,label\nhello,pos\nworld,neg\n")
            test = self.write_csv(directory, "test.csv",
                                  "text,label\nnew,pos\n")
            with self.assertRaisesRegex(ValueError, "missing text or label"):
                impact(original, cleaned, test, "text", "label")

    def test_missing_training_label_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original = self.write_csv(directory, "original.csv",
                                      "text,label\nhello,\nworld,neg\n")
            cleaned = self.write_csv(directory, "cleaned.csv",
                                     "text,label\nhello,pos\nworld,neg\n")
            test = self.write_csv(directory, "test.csv",
                                  "text,label\nnew,pos\n")
            with self.assertRaisesRegex(ValueError, "missing text or label"):
                impact(original, cleaned, test, "text", "label")

    def test_empty_test_data_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original = self.write_csv(directory, "original.csv",
                                      "text,label\nhello,pos\nworld,neg\n")
            cleaned = self.write_csv(directory, "cleaned.csv",
                                     "text,label\nhello,pos\nworld,neg\n")
            test = self.write_csv(directory, "test.csv", "text,label\n")
            with self.assertRaisesRegex(ValueError, "Test data is empty"):
                impact(original, cleaned, test, "text", "label")

    def test_valid_training_and_test_data_are_scored(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            train = "text,label\nbright sunny day,pos\nwonderful good news,pos\nawful dark night,neg\nterrible bad news,neg\n"
            original = self.write_csv(directory, "original.csv", train)
            cleaned = self.write_csv(directory, "cleaned.csv", train)
            test = self.write_csv(directory, "test.csv",
                                  "text,label\nsunny bright morning,pos\ndark awful evening,neg\n")
            result = impact(original, cleaned, test, "text", "label")
            self.assertEqual(set(result), {"original", "cleaned"})
            self.assertEqual(result["original"]["train_rows"], 4)
