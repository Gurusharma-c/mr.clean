"""Rough comparison key for Tamil script and Tanglish. Not a readable transliteration."""
import re
from .preprocessing import normalize

CONSONANTS = dict(zip("கஙசஞடணதநபமயரலவழளறனஜஷஸஹ",
    "k ng s nj t n t n p m y r l v l l r n j s s h".split()))
VOWELS = dict(zip("அஆஇஈஉஊஎஏஐஒஓஔ", "a aa i ii u uu e ee ai o oo au".split()))
SIGNS = dict(zip("ாிீுூெேைொோௌ", "aa i ii u uu e ee ai o oo au".split()))
PULLI = "\u0bcd"


def romanize(text):
    out = []
    for i, ch in enumerate(text):
        following = text[i + 1] if i + 1 < len(text) else ""
        if ch in CONSONANTS:
            out.append(CONSONANTS[ch])
            if following != PULLI and following not in SIGNS:
                out.append("a")
        elif ch != PULLI:
            out.append(VOWELS.get(ch) or SIGNS.get(ch) or ch)
    return "".join(out)


def match_key(text, keep_long=False, *, normalized=False):
    s = romanize(text if normalized else normalize(text))
    for old, new in (("zh", "l"), ("th", "t"), ("dh", "t"), ("ch", "s"), ("sh", "s")):
        s = s.replace(old, new)
    s = s.translate(str.maketrans("dbg", "tpk")).replace("nkk", "nk")
    s = re.sub(r"[^\w\s]", " ", s)
    repeated = r"([b-df-hj-np-tv-z])\1+" if keep_long else r"([a-z])\1+"
    s = re.sub(repeated, r"\1", s)  # enakku -> enaku
    return " ".join(s.split())
