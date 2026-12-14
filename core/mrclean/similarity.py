import math
import re
from collections import Counter, defaultdict

from .minhash import LSHIndex
from .preprocessing import normalize
from .transliteration import match_key

NEGATIONS = {"not", "no", "never", "illa", "illai", "ila", "ilai", "alla", "இல்லை", "இல்ல", "அல்ல"}


class UnionFind:
    def __init__(self, n):
        self.parent = list(range(n))

    def find(self, x):
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        self.parent[self.find(a)] = self.find(b)


def edit_similarity(a, b):
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[-1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return 1 - previous[-1] / max(len(a), len(b), 1)


def _max_edit_distance(max_length, threshold):
    denominator = max(max_length, 1)
    if threshold > 1:
        return -1
    if math.isnan(threshold):
        return max_length
    low, high = 0, max_length + 1
    while low + 1 < high:
        middle = (low + high) // 2
        if 1 - middle / denominator >= threshold:
            low = middle
        else:
            high = middle
    return low


def _banded_edit_distance(a, b, max_distance):
    n, m = len(a), len(b)
    if abs(n - m) > max_distance:
        return None

    infinity = max_distance + 1
    previous = [j if j <= max_distance else infinity for j in range(m + 1)]
    for i, ca in enumerate(a, 1):
        start, end = max(1, i - max_distance), min(m, i + max_distance)
        current = [infinity] * (m + 1)
        if i <= max_distance:
            current[0] = i
        for j in range(start, end + 1):
            current[j] = min(previous[j] + 1, current[j - 1] + 1,
                             previous[j - 1] + (ca != b[j - 1]))

        first, last = max(0, i - max_distance), min(m, i + max_distance)
        if min(current[j] + abs((n - i) - (m - j))
               for j in range(first, last + 1)) > max_distance:
            return None
        previous = current

    distance = previous[m]
    return distance if distance <= max_distance else None


def _character_distance_lower_bound(a_chars, b_chars):
    i = j = difference = 0
    while i < len(a_chars) or j < len(b_chars):
        if i == len(a_chars):
            char = b_chars[j]
            start = j
            while j < len(b_chars) and b_chars[j] == char:
                j += 1
            difference += j - start
        elif j == len(b_chars):
            char = a_chars[i]
            start = i
            while i < len(a_chars) and a_chars[i] == char:
                i += 1
            difference += i - start
        elif a_chars[i] == b_chars[j]:
            char = a_chars[i]
            start_i, start_j = i, j
            while i < len(a_chars) and a_chars[i] == char:
                i += 1
            while j < len(b_chars) and b_chars[j] == char:
                j += 1
            difference += abs((i - start_i) - (j - start_j))
        elif a_chars[i] < b_chars[j]:
            char = a_chars[i]
            start = i
            while i < len(a_chars) and a_chars[i] == char:
                i += 1
            difference += i - start
        else:
            char = b_chars[j]
            start = j
            while j < len(b_chars) and b_chars[j] == char:
                j += 1
            difference += j - start
    return (difference + 1) // 2


def _bounded_edit_similarity(a, b, threshold, a_chars=None, b_chars=None):
    if not math.isfinite(threshold):
        score = edit_similarity(a, b)
        return None if score < threshold else score

    max_length = max(len(a), len(b))
    max_distance = _max_edit_distance(max_length, threshold)
    if max_distance < 0 or abs(len(a) - len(b)) > max_distance:
        return None

    if a_chars is None:
        a_chars = "".join(sorted(a))
    if b_chars is None:
        b_chars = "".join(sorted(b))
    if _character_distance_lower_bound(a_chars, b_chars) > max_distance:
        return None

    distance = _banded_edit_distance(a, b, max_distance)
    if distance is None:
        return None
    score = 1 - distance / max(max_length, 1)
    return score if score >= threshold else None


def trigrams(key):
    padded = f"  {key} "
    return {padded[i:i + 3] for i in range(len(padded) - 2)}


def has_negation(text):
    return bool(NEGATIONS & set(normalize(text).replace(".", " ").replace(",", " ").split()))


def numbers(text):
    return sorted(re.findall(r"\d+(?:[.,]\d+)?", normalize(text)))


def is_tamil(text):
    return any("\u0b80" <= c <= "\u0bff" for c in text)


def find_matches(rows, text_col, threshold=0.85, max_posting=500, keep_long=False, use_minhash=False):
    lsh = LSHIndex() if use_minhash else None
    """Returns (pairs, groups, stats). Every match is a candidate for human review."""
    index, pairs, compared = defaultdict(list), [], 0
    keys = [match_key(r[text_col], keep_long) for r in rows]
    character_counts = ["".join(sorted(key)) for key in keys]
    negations = [has_negation(row[text_col]) for row in rows]
    number_values = [tuple(numbers(row[text_col])) for row in rows]
    leader = list(range(len(rows)))  # each text joins the group of ONE leader, so chains cannot form
    unique = {}  # normalized text -> first row index
    for i, row in enumerate(rows):
        text, key = normalize(row[text_col]), keys[i]
        if not key:
            continue
        if text in unique:
            leader[i] = leader[unique[text]]
            continue
        unique[text] = i
        grams = trigrams(key)
        if lsh:
            shared = dict.fromkeys(lsh.query_and_add(grams, i), len(grams))
        else:
            shared = Counter(j for g in grams if len(index[g]) <= max_posting for j in index[g])
        best, best_score = i, 0.0
        scores = {}
        for j, count in shared.items():
            if count < 0.3 * len(grams):
                continue
            # lengths too different to ever reach the threshold
            if min(len(key), len(keys[j])) < threshold * max(len(key), len(keys[j])):
                continue
            compared += 1
            score = _bounded_edit_similarity(
                key, keys[j], threshold, character_counts[i], character_counts[j])
            if score is None:
                continue
            scores[j] = score
            other = rows[j][text_col]
            if key != keys[j]:
                kind = "near duplicate"
            elif is_tamil(text) != is_tamil(other):
                kind = "cross-script match"
            else:
                kind = "spelling or punctuation variant"
            warning = negations[i] != negations[j]
            numbers_differ = number_values[i] != number_values[j]
            pairs.append({"rows": [j + 1, i + 1], "type": kind, "score": round(score, 3),
                          "negation_warning": warning, "number_warning": numbers_differ})
            if warning or numbers_differ:  # never auto-group sentences that differ in negation or numbers
                continue
            top = leader[j]
            if top not in scores:
                scores[top] = _bounded_edit_similarity(
                    key, keys[top], threshold, character_counts[i], character_counts[top])
            to_leader = score if top == j else scores[top]
            if to_leader is not None and to_leader >= threshold \
                    and negations[i] == negations[top] \
                    and number_values[i] == number_values[top] and to_leader > best_score:
                best, best_score = top, to_leader
        leader[i] = best
        for g in grams:
            index[g].append(i)
    members = defaultdict(list)
    for i, key in enumerate(keys):
        if key:
            members[leader[i]].append(i + 1)
    groups = [g for g in members.values() if len(g) > 1]
    n = len(unique)
    stats = {"unique_texts": n, "comparisons": compared, "all_pairs": n * (n - 1) // 2}
    return pairs, groups, stats
