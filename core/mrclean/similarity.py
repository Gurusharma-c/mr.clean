import math
import re
from time import perf_counter
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation

from .minhash import LSHIndex
from .preprocessing import cell_text, normalize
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
    # Equal ends do not contribute to edit distance, including for lyric variants.
    start = 0
    while start < min(len(a), len(b)) and a[start] == b[start]:
        start += 1
    a, b = a[start:], b[start:]
    end = 0
    while end < min(len(a), len(b)) and a[-end - 1] == b[-end - 1]:
        end += 1
    if end:
        a, b = a[:-end], b[:-end]
    if not a or not b:
        distance = max(len(a), len(b))
        return distance if distance <= max_distance else None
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
    a_chars, b_chars = Counter(a_chars), Counter(b_chars)
    difference = sum(abs(a_chars[c] - b_chars[c]) for c in a_chars.keys() | b_chars.keys())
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
        a_chars = Counter(a)
    if b_chars is None:
        b_chars = Counter(b)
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


def _qgram_distance_lower_bound(a, b, a_total=None, b_total=None):
    overlap = sum(min(n, b.get(gram, 0)) for gram, n in a.items())
    largest = max(sum(a.values()) if a_total is None else a_total,
                  sum(b.values()) if b_total is None else b_total)
    return (largest - overlap + 2) // 3


def has_negation(text, *, normalized=False):
    text = text if normalized else normalize(text)
    return bool(NEGATIONS & set(text.replace(".", " ").replace(",", " ").split()))


def numbers(text, *, normalized=False):
    # Keep signs, leading-dot decimals and exponents. Commas are accepted only
    # as unambiguous groups of three; other comma formats remain review-only.
    signs = str.maketrans({"−": "-", "﹣": "-", "－": "-", "＋": "+",
                          "‒": "-", "–": "-", "—": "-"})
    tokens = re.findall(r"[+\-]?\s*(?:\d+(?:[.,]\d+)*|[.,]\d+)(?:[eE][+\-]?\d+)?",
                        (text if normalized else normalize(text)).translate(signs))
    values = []
    for token in tokens:
        token = re.sub(r"\s+", "", token)
        if "," in token:
            if re.fullmatch(r"[+\-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?(?:[eE][+\-]?\d+)?", token):
                token = token.replace(",", "")
            else:
                values.append("ambiguous:" + token)
                continue
        try:
            value = Decimal(token)
            if value.is_zero():
                values.append("0")
                continue
            sign, digits, exponent = value.as_tuple()
            digits = list(digits)
            while digits[-1] == 0:
                digits.pop()
                exponent += 1
            # No float rounding, context rounding, or expansion of huge exponents.
            values.append(("-" if sign else "") + "".join(map(str, digits)) + "e" + str(exponent))
        except InvalidOperation:
            values.append("ambiguous:" + token)
    # Reordered values can change meaning (for example, a reversed range).
    return values


def is_tamil(text):
    return any("\u0b80" <= c <= "\u0bff" for c in cell_text(text))


def find_matches(rows, text_col, threshold=0.85, max_posting=None, keep_long=False, use_minhash=False,
                 normalized=None, progress=None):
    """Return review candidates; only explicit MinHash/posting caps approximate recall."""
    lsh = LSHIndex() if use_minhash else None
    started = perf_counter()
    index, pairs, compared = defaultdict(list), [], 0
    texts = normalized if normalized is not None else [normalize(r[text_col]) for r in rows]
    keys = [match_key(text, keep_long, normalized=True) for text in texts]
    character_counts = [Counter(key) for key in keys]
    gram_counts = []
    for key in keys:
        padded = f"  {key} "
        gram_counts.append(Counter(padded[i:i + 3] for i in range(len(padded) - 2)))
    gram_totals = [sum(counts.values()) for counts in gram_counts]
    negations = [has_negation(text, normalized=True) for text in texts]
    number_values = [tuple(numbers(text, normalized=True)) for text in texts]
    prep_seconds = perf_counter() - started
    candidate_seconds = edit_seconds = minhash_seconds = 0.0
    edit_comparisons = qgram_rejections = 0
    leader = list(range(len(rows)))  # each text joins the group of ONE leader, so chains cannot form
    unique = {}  # normalized text -> first row index
    for i, row in enumerate(rows):
        text, key = texts[i], keys[i]
        if not key:
            continue
        if text in unique:
            leader[i] = leader[unique[text]]
            continue
        unique[text] = i
        candidate_started = perf_counter()
        grams = gram_counts[i].keys()
        if lsh:
            minhash_started = perf_counter()
            shared = dict.fromkeys(lsh.query_and_add(grams, i), len(grams))
            minhash_seconds += perf_counter() - minhash_started
        elif max_posting is None and (not math.isfinite(threshold) or threshold <= 2 / 3):
            # Below this threshold a true match need not share any trigram.
            shared = dict.fromkeys((j for j in unique.values() if j != i), len(grams))
        else:
            shared = Counter(j for g in grams if max_posting is None or len(index[g]) <= max_posting for j in index[g])
        candidate_seconds += perf_counter() - candidate_started
        best, best_score = i, 0.0
        scores = {}
        for j, count in shared.items():
            if max_posting is not None and count < 0.3 * len(grams):
                continue
            # lengths too different to ever reach the threshold
            limit = _max_edit_distance(max(len(key), len(keys[j])), threshold)
            if abs(len(key) - len(keys[j])) > limit:
                continue
            compared += 1
            # One edit destroys at most three trigrams. Multiplicity makes this
            # a necessary condition, unlike a heuristic percentage of shared grams.
            if math.isfinite(threshold):
                if _qgram_distance_lower_bound(gram_counts[i], gram_counts[j], gram_totals[i], gram_totals[j]) > limit:
                    qgram_rejections += 1
                    continue
            edit_comparisons += 1
            edit_started = perf_counter()
            score = _bounded_edit_similarity(
                key, keys[j], threshold, character_counts[i], character_counts[j])
            edit_seconds += perf_counter() - edit_started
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
                edit_comparisons += 1
                edit_started = perf_counter()
                scores[top] = _bounded_edit_similarity(
                    key, keys[top], threshold, character_counts[i], character_counts[top])
                edit_seconds += perf_counter() - edit_started
            to_leader = score if top == j else scores[top]
            if to_leader is not None and to_leader >= threshold \
                    and negations[i] == negations[top] \
                    and number_values[i] == number_values[top] and to_leader > best_score:
                best, best_score = top, to_leader
        leader[i] = best
        for g in grams:
            index[g].append(i)
        if progress and (i + 1) % 50 == 0:
            progress(f"Comparing similar records ({i + 1}/{len(rows)})")
    members = defaultdict(list)
    for i, key in enumerate(keys):
        if key:
            members[leader[i]].append(i + 1)
    groups = [g for g in members.values() if len(g) > 1]
    n = len(unique)
    stats = {"unique_texts": n, "comparisons": compared, "all_pairs": n * (n - 1) // 2,
             "edit_comparisons": edit_comparisons, "qgram_rejections": qgram_rejections,
             "timings": {"text_keys": prep_seconds, "candidate_generation": candidate_seconds,
                         "minhash": minhash_seconds, "edit_distance": edit_seconds}}
    return pairs, groups, stats
