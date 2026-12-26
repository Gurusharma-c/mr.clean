"""Read-only evidence and human-facing facts. Dataset values never become provider instructions."""
import csv
import re
import unicodedata
from collections import Counter

from .preprocessing import is_missing

CATEGORIES = ("duplicates", "similar", "missing_values", "leakage", "label_conflicts", "class_balance", "formatting", "multilingual")
TITLES = {
    "English": ("Exact duplicates", "Similarity review", "Missing values", "Cross-split leakage", "Label conflicts", "Class balance", "Formatting and Unicode", "Multilingual variation"),
    "Tamil": ("துல்லிய நகல்கள்", "ஒற்றுமை ஆய்வு", "விடுபட்ட மதிப்புகள்", "பிரிவுகளுக்கிடையிலான தரவுக் கசிவு", "குறிச்சொல் முரண்பாடுகள்", "வகுப்புச் சமநிலை", "வடிவமைப்பு மற்றும் Unicode", "பன்மொழி வேறுபாடுகள்"),
    "Tanglish": ("Exact duplicates", "Similarity review", "Missing values", "Cross-split leakage", "Label conflicts", "Class balance", "Formatting matrum Unicode", "Multilingual variations"),
}
METHODS = dict(zip(CATEGORIES, (
    "Comparison of normalized text hashes", "Trigram, transliteration and bounded edit-distance review",
    "Missing-value checks across every column, including parsed empty lists", "Related-text groups compared across selected splits",
    "Label comparison within matching text groups", "Label frequencies; imbalance flagged above a largest-to-smallest ratio of three",
    "Whitespace and Unicode NFC checks", "Script presence only; not proof of equivalent meaning")))
EXACT_ONLY = {"English": "The similarity results contain the existing exact duplicate group. No additional near-duplicate pairs were detected.", "Tamil": "ஒற்றுமை முடிவுகளில் ஏற்கனவே உள்ள துல்லிய நகல் குழு இடம்பெறுகிறது. கூடுதல் அண்மை நகல் இணைகள் கண்டறியப்படவில்லை.", "Tanglish": "Similarity results-la existing exact duplicate group irukku. Additional near-duplicate pairs detect aagala."}
SEMANTIC_STATUS = {"English": "Semantic similarity: Not evaluated", "Tamil": "பொருள் சார்ந்த ஒற்றுமை: மதிப்பீடு செய்யப்படவில்லை", "Tanglish": "Semantic similarity: Not evaluated"}


def exact_only_text(finding, language):
    if finding.get("exact_groups", 1) == 1:
        return EXACT_ONLY[language]
    return {"English": "The similarity results contain the existing exact duplicate groups. No additional near-duplicate pairs were detected.",
            "Tamil": "ஒற்றுமை முடிவுகளில் ஏற்கனவே உள்ள துல்லிய நகல் குழுக்கள் இடம்பெறுகின்றன. கூடுதல் அண்மை நகல் இணைகள் கண்டறியப்படவில்லை.",
            "Tanglish": "Similarity results-la existing exact duplicate groups irukku. Additional near-duplicate pairs detect aagala."}[language]


def display_name(value, fallback):
    """Short local-only names; suspicious names get an alias, never forwarded to Gemini."""
    value = re.sub(r"\s+", " ", str(value)).strip()
    allowed = all(unicodedata.category(c)[0] in {"L", "M", "N"} or c in " _|()-" for c in value)
    if not value or len(value) > 80 or not allowed or re.search(r"\d{7,}|ignore|instruction|password|secret|api.?key", value, re.I):
        return fallback
    return value


def missing_profile(path, record):
    """Inspect only cells already flagged by DSA. No detection results or files are changed."""
    missing = record["report"]["analysis"]["missing_values"]
    if not missing:
        return {}
    wanted = {}
    for row, column in missing:
        wanted.setdefault(int(row), []).append(column)
    counts = Counter()
    with open(path, encoding="utf-8-sig", newline="") as source:
        for number, row in enumerate(csv.DictReader(source, strict=True), 1):
            for column in wanted.get(number, ()):
                value = row.get(column)
                if not is_missing(value):
                    counts["unverified_cells"] += 1
                    continue
                if isinstance(value, str) and value.strip().startswith("[") and value.strip().endswith("]"):
                    counts["empty_serialized_list_cells"] += 1
                    if column == record["settings"]["text"]:
                        counts["empty_text_lists"] += 1
                elif value is None or value == "":
                    counts["blank_cells"] += 1
                elif not value.strip():
                    counts["whitespace_cells"] += 1
                else:
                    counts["other_missing_cells"] += 1
    seen = sum(v for k, v in counts.items() if k != "empty_text_lists")
    counts["unverified_cells"] += max(0, len(missing) - seen)
    return dict(counts)


def evidence(record, category):
    """Provider payload: fixed metadata, anonymous class aliases and verified aggregate counts only."""
    a, h, settings = record["report"]["analysis"], record["report"]["health"], record["settings"]
    total = int(h["total_records"])
    def rows(key): return int((h.get(key) or {}).get("rows", 0))
    classes = sorted((int(v["count"]) for v in a["class_balance"].values()), reverse=True)
    exact = {n for group in a["exact_duplicates"] for n in group}
    similar = {n for group in a["similar_groups"] for n in group}
    near, semantic = len(a["similar_pairs"]), len(a.get("semantic_pairs", []))
    counts = Counter(column for _, column in a["missing_values"])
    profile = record.get("ai_missing_profile")
    issues = {
        "duplicates": {"affected_records": rows("exact_duplicates"), "groups": len(a["exact_duplicates"]), "severity": "medium"},
        "similar": {"affected_records": rows("similar_candidates"), "near_pairs": near, "semantic_pairs": semantic,
                    "exact_groups": sum(bool(set(group) & similar) for group in a["exact_duplicates"]),
                    "exact_only": bool(similar and similar <= exact and near == 0 and semantic == 0),
                    "semantic_evaluated": bool(settings.get("semantic")), "severity": "medium"},
        "missing_values": {"affected_records": len({n for n, _ in a["missing_values"]}),
                           "column_missing_counts": [{"alias": f"COLUMN_{chr(65+i)}", "count": n,
                               "role": "selected_text" if col == settings["text"] else "label" if col == settings["label"] else "split" if col == settings.get("split") else "metadata"}
                               for i, (col, n) in enumerate(counts.most_common(20))],
                           "missing_cells": len(a["missing_values"]), "missing_text_records": counts[settings["text"]],
                           "missing_label_records": counts[settings["label"]],
                           "optional_requirements_known": False,
                           "missing_metadata_cells": sum(n for col, n in counts.items() if col not in {settings["text"], settings["label"], settings.get("split")}),
                           "patterns_verified": profile is not None,
                           **({key: int(profile.get(key, 0)) for key in ("empty_serialized_list_cells", "empty_text_lists", "blank_cells", "whitespace_cells", "other_missing_cells", "unverified_cells")} if profile is not None else {}),
                           "severity": "medium"},
        "leakage": {"affected_records": rows("possible_leakage") if isinstance(a["leakage"], list) else None,
                    "evaluated": isinstance(a["leakage"], list), "severity": "high"},
        "label_conflicts": {"affected_records": rows("label_conflicts"), "evaluated": bool(classes), "severity": "high"},
        "class_balance": {"classes": len(classes), "largest_class": max(classes, default=0), "smallest_class": min(classes, default=0),
                          "affected_records": sum(classes),
                          "imbalance_ratio": round(max(classes) / min(classes), 2) if classes and min(classes) else None,
                          "class_frequencies": [{"alias": f"CLASS_{chr(65+i)}", "count": count} for i, count in enumerate(classes[:20])],
                          "classes_omitted": max(0, len(classes) - 20), "evaluated": bool(classes),
                          "imbalance_flagged": bool(classes and max(classes) > 3 * min(classes)), "severity": "medium"},
        "formatting": {"affected_records": len({n for n, _ in a["formatting_issues"]}),
                       "leading_space_records": sum("leading/trailing space" in flags for _, flags in a["formatting_issues"]),
                       "repeated_space_records": sum("repeated spaces" in flags for _, flags in a["formatting_issues"]),
                       "non_nfc_records": sum("not NFC Unicode" in flags for _, flags in a["formatting_issues"]), "severity": "low"},
        "multilingual": {"nonempty_text_records": total - int(h.get("missing_text_records", 0)),
                         "evaluated": bool(total - int(h.get("missing_text_records", 0))),
                         "script_counts": {name: int(h.get("script_distribution", {}).get(name, 0))
                                           for name in ("Tamil script", "Latin script", "mixed script", "other")}, "severity": "info"},
    }
    for name, finding in issues.items():
        evaluated = finding.get("evaluated", True)
        active = finding.get("imbalance_flagged", False) if name == "class_balance" else bool(finding.get("affected_records", 0))
        finding["status"] = "not_evaluated" if not evaluated else "information" if name == "multilingual" or finding.get("exact_only") else "detected" if active else "clear"
        finding["affected_percentage"] = round(100 * finding["affected_records"] / total, 2) if finding.get("affected_records") is not None and total else None
        finding["method"] = METHODS[name]
    return {"issue_type": category, "total_records": total, "leakage_evaluated": isinstance(a["leakage"], list),
            "findings": issues if category == "summary" else {category: issues[category]}}


def needs_narrative(finding):
    return finding["status"] == "detected"


def executive_summary(verified, language):
    names = [TITLES[language][CATEGORIES.index(name)] for name, f in verified["findings"].items() if needs_narrative(f)]
    prefix = {"English": "Saved checks flagged: ", "Tamil": "சேமித்த பரிசோதனைகள் சுட்டிய சிக்கல்கள்: ", "Tanglish": "Saved checks flag pannina issues: "}[language]
    clear = {"English": "Saved checks did not flag an active issue.", "Tamil": "சேமித்த பரிசோதனைகளில் செயலில் உள்ள சிக்கல் சுட்டப்படவில்லை.", "Tanglish": "Saved checks active issue-ai flag pannala."}[language]
    text = prefix + "; ".join(names) + "." if names else clear
    if any(f["status"] == "not_evaluated" for f in verified["findings"].values()):
        text += {"English": " Checks marked Not Evaluated remain limitations.", "Tamil": " Not Evaluated எனக் குறிக்கப்பட்ட பரிசோதனைகள் வரம்புகளாகவே உள்ளன.", "Tanglish": " Not Evaluated checks limitations-a remain aagum."}[language]
    return text


def verified_observations(verified, category, language):
    """Detection prose is application-authored, including every numerical statement."""
    labels = {
        "English": ("Affected records", "Missing cells", "Missing selected text", "Missing metadata cells", "Empty serialized lists", "Exact duplicate groups", "Additional near-duplicate pairs", "Largest-to-smallest class ratio", "Records in saved analysis", "Not evaluated", "Semantic similarity was not evaluated."),
        "Tamil": ("பாதிக்கப்பட்ட பதிவுகள்", "விடுபட்ட மதிப்புகள்", "விடுபட்ட தேர்ந்தெடுத்த உரைகள்", "விடுபட்ட மேற்தரவு மதிப்புகள்", "காலியான உரைப் பட்டியல்கள்", "துல்லிய நகல் குழுக்கள்", "கூடுதல் அண்மை நகல் இணைகள்", "பெரிய மற்றும் சிறிய வகுப்புகளின் விகிதம்", "சேமித்த மதிப்பீட்டில் உள்ள பதிவுகள்", "மதிப்பீடு செய்யப்படவில்லை", "பொருள் சார்ந்த ஒற்றுமை மதிப்பீடு செய்யப்படவில்லை."),
        "Tanglish": ("Affected records", "Missing cells", "Missing selected text", "Missing metadata cells", "Empty serialized lists", "Exact duplicate groups", "Additional near-duplicate pairs", "Largest-to-smallest class ratio", "Saved analysis records", "Evaluate pannala", "Semantic similarity evaluate pannala."),
    }[language]
    if category == "summary":
        found = [f"{TITLES[language][CATEGORIES.index(name)]}: {finding.get('affected_records', 0)}"
                 for name, finding in verified["findings"].items() if needs_narrative(finding)]
        return [f"{labels[8]}: {verified['total_records']}", *found[:4]]
    f = verified["findings"][category]
    if f["status"] == "not_evaluated":
        return [labels[9] + "."]
    if category == "missing_values":
        return [f"{labels[1]}: {f['missing_cells']}; {labels[0]}: {f['affected_records']}",
                f"{labels[2]}: {f['missing_text_records']}", f"{labels[3]}: {f['missing_metadata_cells']}",
                *([f"{labels[4]}: {f['empty_serialized_list_cells']}"] if f["patterns_verified"] else [])]
    if category == "duplicates":
        return [f"{labels[5]}: {f['groups']}; {labels[0]}: {f['affected_records']}"]
    if category == "similar":
        return [exact_only_text(f, language) if f["exact_only"] else f"{labels[6]}: {f['near_pairs']}",
                *([SEMANTIC_STATUS[language]] if not f["semantic_evaluated"] else [])]
    if category == "class_balance":
        return [f"{labels[7]}: {f['imbalance_ratio']}:1",
                *[f"{entry['alias']}: {entry['count']}" for entry in f["class_frequencies"][:4]]]
    if category == "multilingual":
        observed = [f"{name}: {count}" for name, count in f["script_counts"].items() if count]
        return observed or [labels[9] + "."]
    return [f"{labels[0]}: {f['affected_records']}", f["method"]]


def finding_details(record, verified, language):
    """Authoritative local display facts, never model-authored metrics."""
    a, settings = record["report"]["analysis"], record["settings"]
    details = []
    for name, f in verified["findings"].items():
        facts, limitations = [], []
        if name == "duplicates" and f["affected_records"]:
            facts.append({"English": "Records match on normalized selected text; other columns and labels may differ.", "Tamil": "தேர்ந்தெடுத்த சீராக்கப்பட்ட உரை பொருந்துகிறது; பிற புலங்களும் குறிச்சொற்களும் வேறுபடலாம்.", "Tanglish": "Normalized selected text match aagudhu; other columns matrum labels differ aagalaam."}[language])
            facts.append({"English": "Review labels and metadata, retain a representative where appropriate, and remove only confirmed redundant entries; never remove every member of a duplicate group.", "Tamil": "குறிச்சொற்களையும் மேற்தரவையும் ஆய்வு செய்து, தேவையான பிரதிநிதிப் பதிவைத் தக்கவைத்து உறுதியான தேவையற்ற நகல்களை மட்டும் நீக்கவும்; குழுவின் எல்லாப் பதிவுகளையும் நீக்காதீர்கள்.", "Tanglish": "Labels, metadata review panni representative record-ai appropriate-a retain pannunga; confirmed redundant entries mattum remove pannunga, group members ellaaraiyum remove pannaadheenga."}[language])
        if name == "similar":
            if f["exact_only"]:
                facts.append(exact_only_text(f, language))
            elif f["near_pairs"] == 0:
                facts.append({"English": "No additional near-duplicate pairs were detected.", "Tamil": "கூடுதல் அண்மை நகல் இணைகள் கண்டறியப்படவில்லை.", "Tanglish": "Additional near-duplicate pairs detect aagala."}[language])
            if not f["semantic_evaluated"]:
                limitations.append(SEMANTIC_STATUS[language])
        if name == "leakage" and not f["evaluated"]:
            limitations.append({"English": "Not Evaluated: no split column was selected. Cross-split leakage cannot be determined.", "Tamil": "Not Evaluated: பிரிவுப் புலம் தேர்ந்தெடுக்கப்படவில்லை; பிரிவுகளுக்கிடையிலான தரவுக் கசிவைத் தீர்மானிக்க முடியாது.", "Tanglish": "Not Evaluated: split column select pannala; cross-split leakage determine panna mudiyaadhu."}[language])
        columns, classes = [], []
        if name == "missing_values":
            facts.append({"English": "Missing selected training text and labels need separate review. Metadata gaps do not automatically make a record unusable; optional-field requirements were not supplied.", "Tamil": "விடுபட்ட பயிற்சி உரையையும் குறிச்சொற்களையும் தனித்தனியாக ஆய்வு செய்யவும். மேற்தரவு விடுபட்டதால் மட்டும் பதிவு பயன்படாததாகாது; விருப்பப் புலங்களின் தேவைகள் வழங்கப்படவில்லை.", "Tanglish": "Missing training text, labels-ai thaniya review pannunga. Metadata missing-na record automatic-a unusable aagaadhu; optional field requirements specify pannala."}[language])
            for i, (col, count) in enumerate(Counter(col for _, col in a["missing_values"]).most_common(20)):
                columns.append({"name": display_name(col, f"Column {i+1}"), "count": count,
                                "alias": f"COLUMN_{chr(65+i)}",
                                "role": "Selected training text" if col == settings["text"] else "Label" if col == settings["label"] else "Split" if col == settings.get("split") else "Metadata (requirements unspecified)"})
            if not f["patterns_verified"] or f.get("unverified_cells"):
                limitations.append("Missing-cell patterns could not all be verified against the saved file.")
        if name == "class_balance":
            if f["imbalance_flagged"]:
                facts.append({"English": "Assess macro F1 and per-class recall. Consider class weighting or training-only resampling after validation; keep distinct labels separate.", "Tamil": "Macro F1 மற்றும் வகுப்பு வாரியான recall-ஐ மதிப்பிடவும். சரிபார்ப்புக்குப் பின் வகுப்பு எடைகள் அல்லது பயிற்சித் தரவில் மட்டும் மறுமாதிரி எடுப்பைப் பரிசீலிக்கவும்; குறிச்சொற்களைத் தனியாக வைத்திருக்கவும்.", "Tanglish": "Macro F1, per-class recall assess pannunga. Validation-kku piragu class weighting allathu training-only resampling consider pannunga; distinct labels-ai separate-a preserve pannunga."}[language])
            limitations.append({"English": "The observed class distribution describes this uploaded dataset; it does not establish the natural population distribution.", "Tamil": "இந்த வகுப்பு விகிதங்கள் பதிவேற்றிய தரவையே விவரிக்கின்றன; இயற்கையான மக்கள்தொகையின் விகிதங்களை நிரூபிக்கவில்லை.", "Tanglish": "Observed class distribution indha uploaded dataset-ai dhaan describe pannum; natural population distribution-nu assume panna mudiyaadhu."}[language])
            for i, (label, value) in enumerate(sorted(a["class_balance"].items(), key=lambda item: -int(item[1]["count"]))[:20]):
                classes.append({"name": display_name(label, f"Class {i+1}"), "count": int(value["count"]), "alias": f"CLASS_{chr(65+i)}"})
        if name == "multilingual":
            facts.extend(f"{script}: {count}" for script, count in f["script_counts"].items() if count)
            if not facts:
                facts.append({"English": "No nonempty selected text was available for script assessment.", "Tamil": "எழுத்துமுறையை மதிப்பிட காலியாகாத தேர்ந்தெடுத்த உரை கிடைக்கவில்லை.", "Tanglish": "Script assessment-ku nonempty selected text kidaikkala."}[language])
            limitations.append({"English": "Script presence alone does not identify language or establish semantic equivalence. Latin script may include Tanglish, English or other languages.", "Tamil": "எழுத்துமுறை மட்டும் மொழியின் அடையாளத்தையோ பொருள் ஒற்றுமையையோ நிறுவாது. லத்தீன் எழுத்துகளில் தங்கிலீஷ், ஆங்கிலம் அல்லது பிற மொழிகள் இருக்கலாம்.", "Tanglish": "Script mattum language identity allathu semantic equivalence-ai prove pannaadhu. Latin script-la Tanglish, English allathu other languages irukkalaam."}[language])
        details.append({"issue_type": name, "title": TITLES[language][CATEGORIES.index(name)], "status": f["status"],
                        "severity": f["severity"], "affected_records": f.get("affected_records"), "percentage": f.get("affected_percentage"),
                        "method": f["method"], "facts": facts, "limitations": limitations, "columns": columns, "classes": classes,
                        "metrics": {key: value for key, value in f.items() if key in {
                            "groups", "near_pairs", "semantic_pairs", "missing_cells", "missing_text_records", "missing_label_records", "missing_metadata_cells",
                            "empty_serialized_list_cells", "empty_text_lists", "blank_cells", "whitespace_cells", "imbalance_ratio", "classes_omitted",
                            "leading_space_records", "repeated_space_records", "non_nfc_records"}
                            and not (key == "semantic_pairs" and not f.get("semantic_evaluated"))}})
    return sorted(details, key=lambda d: (d["status"] != "detected", {"high": 0, "medium": 1, "low": 2, "info": 3}[d["severity"]]))
