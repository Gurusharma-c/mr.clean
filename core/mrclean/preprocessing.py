import ast
import math
import re
import unicodedata


def cell_text(value):
    """Missing numeric values become empty cells; literal strings are preserved."""
    if value is None or isinstance(value, float) and math.isnan(value):
        return ""
    return value if isinstance(value, str) else str(value)


def analysis_text(value):
    """Read flat lyric lists for analysis; never change the stored cell.

    Nested, malformed or oversized literals remain ordinary text. Only scalar
    list elements are supported, so nesting and executable expressions cannot
    reach literal_eval.
    """
    if isinstance(value, str):
        candidate = value.strip()
        if candidate.startswith("[") and candidate.endswith("]") and len(candidate) <= 65_536:
            try:
                node = ast.parse(candidate, mode="eval").body
                if isinstance(node, ast.List) and len(node.elts) <= 4096:
                    for index, item in enumerate(node.elts):
                        if isinstance(item, ast.Name) and item.id in {"nan", "NaN"}:
                            node.elts[index] = ast.Constant(value=None)
                if isinstance(node, ast.List) and len(node.elts) <= 4096 and all(
                    isinstance(item, ast.Constant) and
                    (item.value is None or isinstance(item.value, (str, int, float, bool)))
                    for item in node.elts
                ):
                    value = ast.literal_eval(node)
            except (SyntaxError, ValueError, RecursionError):
                pass
    if isinstance(value, list) and len(value) <= 4096 and all(
        item is None or isinstance(item, (str, int, float, bool)) for item in value
    ):
        return " ".join(cell_text(item) for item in value)
    return cell_text(value)


def is_missing(value, null_markers=()):
    text = analysis_text(value).replace("\u200b", "").replace("\ufeff", "").strip()
    return not text or text.casefold() in {marker.casefold() for marker in null_markers}


def normalize(text):
    """Comparison key only. The original text is never overwritten."""
    text = unicodedata.normalize("NFC", analysis_text(text))
    text = text.replace("\u200b", "").replace("\ufeff", "")
    return re.sub(r"\s+", " ", text).strip().casefold()
