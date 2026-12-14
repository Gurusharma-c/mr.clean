from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate
from xml.sax.saxutils import escape


def write_pdf(data, path):
    """Counts only. Tamil label names would need an embedded Tamil font."""
    style = getSampleStyleSheet()
    story = [Paragraph("Mr.clean Dataset Quality Report", style["Title"])]
    for key, value in data.items():
        story.append(Paragraph(key.replace("_", " ").capitalize(), style["Heading2"]))
        if isinstance(value, dict):
            lines = [f"{k}: {v}" for k, v in value.items()]
        else:
            lines = value if isinstance(value, list) else [value]
        story += [Paragraph(escape("not checked" if l is None else str(l)), style["Normal"]) for l in lines]
    SimpleDocTemplate(str(path)).build(story)
