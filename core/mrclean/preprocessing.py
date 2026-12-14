import re
import unicodedata


def normalize(text):
    """Comparison key only. The original text is never overwritten."""
    text = unicodedata.normalize("NFC", text or "")
    text = text.replace("\u200b", "").replace("\ufeff", "")
    return re.sub(r"\s+", " ", text).strip().casefold()
