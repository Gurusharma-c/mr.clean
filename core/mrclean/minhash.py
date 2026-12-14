"""MinHash with LSH banding: only texts sharing a bucket are compared."""
import random
import zlib
from collections import defaultdict

PRIME = (1 << 61) - 1
_rng = random.Random(42)
PERMS = [(_rng.randrange(1, PRIME), _rng.randrange(PRIME)) for _ in range(64)]


class LSHIndex:
    def __init__(self, rows_per_band=4):
        self.size = rows_per_band
        self.buckets = defaultdict(list)

    def query_and_add(self, grams, item):
        hashes = [zlib.crc32(g.encode()) for g in grams]
        signature = [min((a * h + b) % PRIME for h in hashes) for a, b in PERMS]
        found = set()
        for start in range(0, len(signature), self.size):
            bucket = self.buckets[(start, tuple(signature[start:start + self.size]))]
            found.update(bucket)
            bucket.append(item)
        return found
