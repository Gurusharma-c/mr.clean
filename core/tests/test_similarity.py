import unittest
from itertools import product
from pathlib import Path

from mrclean.pipeline import analyze
from mrclean.similarity import (
    _bounded_edit_similarity,
    edit_similarity,
    find_matches,
)
from mrclean.transliteration import match_key

SAMPLE = Path(__file__).parents[2] / "data" / "samples" / "split_sample.csv"


class TestSimilarity(unittest.TestCase):
    def setUp(self):
        self.report = analyze(SAMPLE, "text", "label", "split")

    def test_cross_script_key(self):
        self.assertEqual(match_key("எனக்கு ரொம்ப பிடிக்கும்"), match_key("Enaku romba pidikum"))

    def test_groups(self):
        self.assertEqual(self.report["similar_groups"], [[1, 2, 3]])

    def test_leakage(self):
        self.assertEqual(self.report["leakage"], [{1: "train", 2: "test", 3: "test"}])


if __name__ == "__main__":
    unittest.main()


class TestGroupConflicts(unittest.TestCase):
    def test_conflict_across_scripts(self):
        report = analyze(SAMPLE, "text", "label", "split")
        self.assertEqual(report["group_label_conflicts"],
                         [{1: "positive", 2: "positive", 3: "negative"}])


class TestBoundedEditDistance(unittest.TestCase):
    def test_matches_full_distance_for_short_strings_and_thresholds(self):
        strings = [""]
        for size in range(1, 5):
            strings.extend("".join(chars) for chars in product("ab", repeat=size))
        for a in strings:
            for b in strings:
                score = edit_similarity(a, b)
                for threshold in (0, 0.5, 0.8, 0.85, 1, 1.1):
                    actual = _bounded_edit_similarity(a, b, threshold)
                    self.assertEqual(actual, score if score >= threshold else None,
                                     (a, b, threshold))

    def test_short_strings_and_english_near_duplicate(self):
        _, exact_groups, _ = find_matches([{"t": "same text"}, {"t": "same text"}], "t")
        self.assertEqual(exact_groups, [[1, 2]])

        pairs, groups, _ = find_matches([{"t": "a!"}, {"t": "a"}], "t")
        self.assertEqual(groups, [[1, 2]])
        self.assertEqual(pairs[0]["score"], 1.0)

        rows = [{"t": "An excellent English movie has a great ending"},
                {"t": "An excellent English movie has a great endin"}]
        self.assertEqual(find_matches(rows, "t")[1], [[1, 2]])

    def test_tanglish_match(self):
        rows = [{"t": "Enaku romba pidikum"}, {"t": "Enakku romba pidikkum"}]
        self.assertEqual(find_matches(rows, "t")[1], [[1, 2]])

    def test_negation_difference_is_reported_but_not_grouped(self):
        rows = [{"t": "This movie is not very good and I dislike the ending"},
                {"t": "This movie is very good and I dislike the ending"}]
        pairs, groups, _ = find_matches(rows, "t")
        self.assertTrue(pairs[0]["negation_warning"])
        self.assertEqual(groups, [])

    def test_frequent_trigrams_do_not_create_false_groups(self):
        rows = [{"t": f"shared phrase across every record payload {i:04d}"} for i in range(12)]
        _, groups, _ = find_matches(rows, "t", max_posting=2)
        self.assertEqual(groups, [])

    def test_rare_trigrams_still_find_matches_with_frequent_prefix(self):
        prefix = "common phrase repeated context "
        rows = [
            {"t": prefix + "special rare phrase contains enough shared trigrams for a match"},
            {"t": prefix + "unrelated token offering diverse vocabulary and content"},
            {"t": prefix + "another distinct sequence carrying fresh words"},
            {"t": prefix + "special rare phrase contains enough shared trigrams for a matchs"},
        ]
        pairs, groups, _ = find_matches(rows, "t", max_posting=2)
        self.assertEqual(groups, [[1, 4]])
        self.assertEqual([pair["rows"] for pair in pairs], [[1, 4]])
