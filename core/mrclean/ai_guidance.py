"""Localized guidance and narrow recommendation safeguards."""
import re

# Observation, possible cause, corrective action, prevention.
GUIDANCE = {
    "English": {
        "duplicates": ("Review normalized-text duplicate groups; repetition may be intentional.", "Repeated imports or merging sources may explain repeated text.", "Review groups and labels; retain representatives only when repetition is unintentional.", "Check normalized hashes before imports and merges."),
        "similar": ("Similarity candidates need review; similarity does not prove duplication.", "Spelling, punctuation, small edits or transliteration may explain matching text.", "Compare actual scores and meaning; preserve negation and numeric distinctions.", "Validate normalization and thresholds against manually reviewed examples."),
        "missing_values": ("Missing-value validation examines incomplete cells across inspected columns.", "Source gaps, extraction or conversion may explain missing values; the cause is unverified.", "Recover information from its source or review incomplete records; do not fabricate training text.", "Validate required fields and parsed empty lists during ingestion."),
        "leakage": ("Check whether cross-split overlap was evaluated and review reported findings.", "Related content may have been assigned to different splits.", "Review confirmed overlaps; preserve test, validation, unknown and blank splits. Remove only confirmed train-side duplicates.", "Use group-aware splits and fit learned preprocessing on training data only."),
        "label_conflicts": ("Review conflicting labels in matching text groups when evaluated.", "Different annotation guidelines or ambiguous meaning may explain disagreement.", "Compare annotation guidelines and obtain human verification; never choose a label automatically.", "Maintain annotation guidelines and review disagreements before merging."),
        "class_balance": ("Review the label distribution and deterministic imbalance flag.", "Uneven source sampling may explain unequal class representation.", "Consider class weights, macro F1 and per-class precision and recall; resample training data only.", "Monitor coverage and collect minority-class data where appropriate."),
        "formatting": ("The check examines whitespace and Unicode normalization in selected text.", "Different sources or encodings may explain representation differences.", "Review whitespace and NFC while preserving original text and meaningful Tamil characters.", "Use consistent encoding and validate normalization during ingestion."),
        "multilingual": ("Tamil, Tanglish and English surface variations can be legitimate.", "Transliteration choices and linguistic context may explain different representations.", "Use multilingual human review before merging; script presence does not prove semantic equivalence.", "Preserve cultural and linguistic variation and retain original records."),
        "summary": ("Review verified findings by priority; incomplete checks limit the assessment.", "Collection, merging or preprocessing may contribute; provenance is needed to establish causes.", "Address flagged high-priority leakage and label conflicts first; then review missing values, duplicates, imbalance and formatting.", "Validate schemas and splits, keep provenance and repeat checks before training."),
    },
    "Tamil": {
        "duplicates": ("ஒரே சீராக்கப்பட்ட உரை கொண்ட குழுக்களை ஆய்வு செய்யுங்கள்; மீள்பதிவுகள் நோக்கமுள்ளதாக இருக்கலாம்.", "மீண்டும் இறக்குமதி செய்தல் அல்லது தரவு இணைப்பு காரணமாக இருக்கலாம்.", "குழுக்களையும் குறிச்சொற்களையும் ஆய்வு செய்து, தேவையற்ற நகல்களை மட்டும் மனித உறுதிப்படுத்தலுடன் நீக்குங்கள்.", "இறக்குமதிக்கு முன் சீராக்கப்பட்ட உரையின் hash மதிப்புகளைச் சரிபாருங்கள்."),
        "similar": ("ஒற்றுமை உள்ள பதிவுகள் நகல்கள் என்று உறுதியாகக் கூற முடியாது.", "எழுத்துமுறை, நிறுத்தக்குறி அல்லது ஒலிபெயர்ப்பு வேறுபாடுகள் காரணமாக இருக்கலாம்.", "பொருள், மறுப்பு மற்றும் எண் வேறுபாடுகளை மனித ஆய்வில் ஒப்பிடுங்கள்.", "மனித ஆய்வு செய்த எடுத்துக்காட்டுகளுடன் ஒற்றுமை வரம்புகளைச் சரிபாருங்கள்."),
        "missing_values": ("பரிசோதிக்கப்பட்ட புலங்களில் விடுபட்ட மதிப்புகளைச் சரிபார்க்கிறது.", "மூலத் தரவு, பிரித்தெடுத்தல் அல்லது மாற்றத்தில் குறைபாடு இருக்கலாம்; காரணம் உறுதியாகவில்லை.", "மூலத்திலிருந்து தகவலை மீட்டெடுங்கள்; பயிற்சி உரையைப் புனையாதீர்கள்.", "கட்டாயப் புலங்களையும் காலியான பட்டியல்களையும் தரவு சேர்க்கும்போது சரிபாருங்கள்."),
        "leakage": ("பிரிவுகளுக்கு இடையிலான ஒற்றுமை பரிசோதிக்கப்பட்டதா என்பதைப் பாருங்கள்.", "தொடர்புள்ள பதிவுகள் வெவ்வேறு பிரிவுகளில் சேர்க்கப்பட்டிருக்கலாம்.", "உறுதியான பயிற்சிப் பிரிவு நகல்களை மட்டும் ஆய்வு செய்யுங்கள்; சோதனை, சரிபார்ப்பு மற்றும் தெரியாத பிரிவுகளைப் பாதுகாக்கவும்.", "குழு அடிப்படையில் பிரிக்கவும்; கற்றுக்கொள்ளும் முன்செயலாக்கத்தைப் பயிற்சித் தரவில் மட்டும் பொருத்தவும்."),
        "label_conflicts": ("பொருந்தும் உரைகளில் முரண்படும் குறிச்சொற்களை மனித ஆய்வு செய்ய வேண்டும்.", "வேறுபட்ட வழிகாட்டுதல்கள் அல்லது தெளிவற்ற பொருள் காரணமாக இருக்கலாம்.", "வழிகாட்டுதலுடன் ஒப்பிட்டு மனித உறுதிப்படுத்தல் பெறுங்கள்; தானாகக் குறிச்சொல் தேர்ந்தெடுக்காதீர்கள்.", "ஒரே வழிகாட்டுதலைப் பின்பற்றி முரண்பாடுகளைச் சரிபாருங்கள்."),
        "class_balance": ("குறிச்சொல் எண்ணிக்கைகளையும் சமநிலையின்மை குறியீட்டையும் ஆய்வு செய்யுங்கள்.", "சமமற்ற தரவு சேகரிப்பு காரணமாக இருக்கலாம்.", "வகுப்பு எடைகள், macro F1 மற்றும் வகுப்பு வாரியான precision, recall ஆகியவற்றைப் பரிசீலிக்கவும்; பயிற்சித் தரவை மட்டும் மறுமாதிரி எடுக்கவும்.", "குறைவாக உள்ள வகுப்புகளின் தரவு சேகரிப்பைக் கண்காணிக்கவும்."),
        "formatting": ("தேர்ந்தெடுத்த உரையில் இடைவெளி மற்றும் Unicode சீராக்கம் பரிசோதிக்கப்படுகிறது.", "வெவ்வேறு மூலங்கள் அல்லது குறியாக்கங்கள் காரணமாக இருக்கலாம்.", "அசல் உரையையும் பொருளுள்ள தமிழ் எழுத்துகளையும் பாதுகாத்து NFC மற்றும் இடைவெளியை ஆய்வு செய்யுங்கள்.", "ஒரே குறியாக்கத்தைப் பயன்படுத்தி தரவு சேர்க்கையில் சரிபாருங்கள்."),
        "multilingual": ("தமிழ், தங்கிலீஷ் மற்றும் ஆங்கில வேறுபாடுகள் இயல்பானவையாக இருக்கலாம்.", "ஒலிபெயர்ப்பு மற்றும் மொழிச் சூழல் காரணமாக இருக்கலாம்.", "இணைப்பதற்கு முன் மொழி அறிந்தவர் பொருளைச் சரிபார்க்க வேண்டும்; எழுத்துமுறை மட்டும் பொருள் ஒற்றுமையை நிரூபிக்காது.", "மொழி மற்றும் பண்பாட்டு வேறுபாடுகளையும் அசல் பதிவுகளையும் பாதுகாக்கவும்."),
        "summary": ("உறுதியான கண்டுபிடிப்புகளை முன்னுரிமைப்படி ஆய்வு செய்யுங்கள்; முழுமையற்ற பரிசோதனைகள் வரம்புகளாகும்.", "சேகரிப்பு அல்லது முன்செயலாக்கம் காரணமாக இருக்கலாம்; மூல வரலாறு தேவை.", "முதலில் உறுதியான பிரிவு ஒற்றுமை மற்றும் குறிச்சொல் முரண்பாடுகள்; பிறகு விடுபட்ட மதிப்புகள், நகல்கள், சமநிலை மற்றும் வடிவமைப்பை ஆய்வு செய்யுங்கள்.", "கட்டமைப்பு மற்றும் பிரிவுகளைச் சரிபார்த்து, பயிற்சிக்கு முன் பரிசோதனையை மீண்டும் இயக்குங்கள்."),
    },
    "Tanglish": {
        "duplicates": ("Normalized text ore maadhiri irukkum groups-ai review pannunga; repetition intentional-a irukkalaam.", "Repeated import allathu source merge kaaranamaaga irukkalaam.", "Groups matrum labels-ai paarthu, confirmed unwanted duplicate mattum review-kku piragu remove pannunga.", "Import-ku munnaadi normalized hash check pannunga."),
        "similar": ("Similarity irundhaalum duplicate-nu urudhi panna mudiyaadhu.", "Spelling, punctuation allathu transliteration vithiyaasam kaaranamaaga irukkalaam.", "Actual scores, meaning, negation matrum number differences-ai human review pannunga.", "Reviewed examples vechu normalization matrum threshold-ai validate pannunga."),
        "missing_values": ("Inspected columns-la missing cells-ai check pannum.", "Source gap, extraction allathu conversion kaaranamaaga irukkalaam; cause confirm aagala.", "Original source-la information recover pannunga; training text-ai karpanaiyaaga uruvaakkaadheenga.", "Required fields matrum parsed empty lists-ai ingestion-la validate pannunga."),
        "leakage": ("Cross-split check evaluate aachaa-nu mudhalil paarunga.", "Related records different splits-la serndhirukkalaam.", "Confirmed train-side overlap mattum review pannunga; test, validation matrum unknown splits-ai preserve pannunga.", "Group-aware split use pannunga; learned preprocessing-ai train data-la mattum fit pannunga."),
        "label_conflicts": ("Matching text-ku conflicting labels irundhaal human review thevai.", "Guidelines vithiyaasam allathu ambiguous meaning kaaranamaaga irukkalaam.", "Guidelines compare panni human confirmation vaangunga; automatic label selection vendaam.", "Annotation guidelines maintain panni disagreement-ai review pannunga."),
        "class_balance": ("Observed class distribution matrum imbalance flag-ai review pannunga.", "Uneven source sampling kaaranamaaga irukkalaam.", "Class weights, macro F1, per-class precision matrum recall consider pannunga; train data mattum resample pannunga.", "Minority class coverage-ai monitor pannunga."),
        "formatting": ("Selected text-la whitespace matrum Unicode normalization check nadakkum.", "Different sources allathu encoding kaaranamaaga irukkalaam.", "Original text matrum meaningful Tamil characters-ai preserve panni NFC, whitespace review pannunga.", "Consistent encoding use panni ingestion-la validate pannunga."),
        "multilingual": ("Tamil, Tanglish, English variations legitimate-a irukkalaam.", "Transliteration choice matrum context kaaranamaaga irukkalaam.", "Merge-ku munnaadi multilingual human review pannunga; script mattum meaning equivalence-ai prove pannaadhu.", "Cultural matrum language variations-ai original records-oda preserve pannunga."),
        "summary": ("Verified findings-ai priority order-la review pannunga; incomplete checks limitations-a irukkum.", "Collection, merge allathu preprocessing kaaranamaaga irukkalaam; provenance thevai.", "Flagged high-priority leakage, label conflicts mudhalil; appuram missing, duplicates, imbalance, formatting review pannunga.", "Schema, splits validate panni training-ku munnaadi analysis-ai rerun pannunga."),
    },
}


def clean_text(value):
    value = re.sub(r"<svg\b.*?</svg>", "", value, flags=re.I | re.S)
    return re.sub(r"(?m)^\s*#{1,6}\s*", "", value.replace("*", "")).strip()


def preventive_advice(category, language, finding):
    advice = {
        "English": {
            "duplicates": ["Check normalized selected-text hashes before importing or merging data.", "Track source identifiers and import batches so repeated imports can be investigated."],
            "similar": ["Validate thresholds on manually reviewed pairs, including negation and numeric differences.", "Keep original text and version any normalization or transliteration rules."],
            "missing_values": ["Document required training fields separately from optional metadata fields.", "Validate selected text after parsing lists; route empty inputs for source recovery rather than fabricating text.", "Monitor completeness by column without automatically rejecting records with optional metadata gaps."],
            "leakage": ["Keep related text groups together when assigning splits.", "Run cross-split overlap checks before training and fit learned preprocessing on training data only."],
            "label_conflicts": ["Use documented annotation guidelines for each distinct label.", "Adjudicate disagreements in matching text groups before combining annotated sources."],
            "class_balance": ["Monitor class frequencies and per-class recall as data is added.", "Collect verified minority-class examples where the intended task requires them.", "Apply weighting or resampling only to training data; keep validation and test sets separate."],
            "formatting": ["Validate observed whitespace patterns at ingestion while preserving original text.", "Version text-cleaning rules and inspect multilingual examples before applying changes."],
        },
        "Tamil": {
            "duplicates": ["இறக்குமதி அல்லது இணைப்புக்கு முன் தேர்ந்தெடுத்த சீராக்கப்பட்ட உரையின் hash-ஐச் சரிபார்க்கவும்.", "மீளிறக்குமதிகளை ஆய்வு செய்ய மூல அடையாளங்களையும் இறக்குமதித் தொகுதிகளையும் பதிவு செய்யவும்."],
            "similar": ["மறுப்பு மற்றும் எண் வேறுபாடுகள் உள்ள மனித ஆய்வு இணைகளுடன் வரம்புகளைச் சரிபார்க்கவும்.", "அசல் உரையைப் பாதுகாத்து சீராக்கம் மற்றும் ஒலிபெயர்ப்பு விதிகளின் பதிப்புகளைப் பதிவு செய்யவும்."],
            "missing_values": ["கட்டாயப் பயிற்சிப் புலங்களையும் விருப்ப மேற்தரவுப் புலங்களையும் தனித்தனியாக வரையறுக்கவும்.", "பட்டியலைப் பிரித்த பின் உரையைச் சரிபார்க்கவும்; காலி உரையைப் புனையாமல் மூல மீட்புக்கு அனுப்பவும்.", "விருப்ப மேற்தரவு விடுபட்ட பதிவுகளைத் தானாக நிராகரிக்காமல் புலம் வாரியான நிறைவை கண்காணிக்கவும்."],
            "leakage": ["தொடர்புள்ள உரைக் குழுக்களை ஒரே பிரிவில் வைத்துப் பிரிக்கவும்.", "பயிற்சிக்கு முன் பிரிவு ஒற்றுமையைச் சரிபார்த்து, கற்றுக்கொள்ளும் முன்செயலாக்கத்தைப் பயிற்சித் தரவில் மட்டும் பொருத்தவும்."],
            "label_conflicts": ["ஒவ்வொரு தனிக் குறிச்சொல்லுக்கும் ஆவணப்படுத்திய வழிகாட்டுதலைப் பயன்படுத்தவும்.", "குறியிட்ட மூலங்களை இணைப்பதற்கு முன் பொருந்தும் உரையின் முரண்பாடுகளை மனித ஆய்வில் தீர்க்கவும்."],
            "class_balance": ["புதிய தரவு சேரும்போது வகுப்பு எண்ணிக்கையையும் வகுப்பு வாரியான recall-ஐயும் கண்காணிக்கவும்.", "பணியின் தேவைக்கேற்ப குறைவான வகுப்புகளின் உறுதியான எடுத்துக்காட்டுகளைச் சேகரிக்கவும்.", "எடை மாற்றம் அல்லது மறுமாதிரி எடுப்பைப் பயிற்சித் தரவில் மட்டும் செய்யவும்; சோதனைப் பிரிவுகளைத் தனியாக வைத்திருக்கவும்."],
            "formatting": ["அசல் உரையைப் பாதுகாத்து காணப்பட்ட இடைவெளி முறைகளைத் தரவு சேர்க்கையில் சரிபார்க்கவும்.", "உரைத் திருத்த விதிகளின் பதிப்புகளைப் பதிவு செய்து பன்மொழி எடுத்துக்காட்டுகளை ஆய்வு செய்யவும்."],
        },
        "Tanglish": {
            "duplicates": ["Import allathu merge-ku munnaadi normalized selected-text hash check pannunga.", "Source identifiers matrum import batches track panni repeated import-ai investigate pannunga."],
            "similar": ["Negation, number differences ulla human-reviewed pairs vechu thresholds validate pannunga.", "Original text preserve panni normalization, transliteration rules-ai version pannunga."],
            "missing_values": ["Required training fields-ai optional metadata fields-lendhu thaniya document pannunga.", "Lists parse pannina piragu text validate pannunga; fabricate pannaama source recovery-ku anuppunga.", "Optional metadata gap-na automatic rejection illaama column completeness monitor pannunga."],
            "leakage": ["Related text groups-ai ore split-la vechu split assign pannunga.", "Training-ku munnaadi overlap check panni learned preprocessing-ai training data-la mattum fit pannunga."],
            "label_conflicts": ["Ovvoru distinct label-kum documented annotation guidelines use pannunga.", "Sources combine panna munnaadi matching-text disagreements-ai human review-la resolve pannunga."],
            "class_balance": ["Data add aagumbodhu class frequencies matrum per-class recall monitor pannunga.", "Task-ku thevai-na verified minority-class examples collect pannunga.", "Weighting allathu resampling training data-la mattum pannunga; validation, test sets separate-a irukkanum."],
            "formatting": ["Original text preserve panni observed whitespace patterns-ai ingestion-la validate pannunga.", "Cleaning rules-ai version panni multilingual examples-ai change-ku munnaadi inspect pannunga."],
        },
    }[language].get(category, [])
    if category == "missing_values":
        schema, text, metadata = advice
        advice = [schema]
        if finding.get("missing_text_records"): advice.append(text)
        if finding.get("missing_label_records"):
            advice.append({"English": "Validate supervised-training label presence and send missing labels for verified human annotation.", "Tamil": "மேற்பார்வைப் பயிற்சிக் குறிச்சொல் உள்ளதா எனச் சரிபார்த்து விடுபட்டவற்றை உறுதியான மனிதக் குறியீட்டுக்கு அனுப்பவும்.", "Tanglish": "Supervised-training label presence validate panni missing labels-ai verified human annotation-ku anuppunga."}[language])
        if finding.get("missing_metadata_cells"): advice.append(metadata)
        if len(advice) < 2:
            advice.append({"English": "Review missing split assignments before leakage evaluation and preserve unknown-split records for human review.", "Tamil": "கசிவு மதிப்பீட்டுக்கு முன் விடுபட்ட பிரிவு மதிப்புகளை ஆய்வு செய்து தெரியாத பிரிவுப் பதிவுகளை மனித ஆய்வுக்காகப் பாதுகாக்கவும்.", "Tanglish": "Leakage evaluation-ku munnaadi missing split assignments review panni unknown-split records-ai human review-ku preserve pannunga."}[language])
    return advice[:3]


def polish_narrative(data, category, language, verified):
    """Keep provider prose, while qualifying hypotheses and enforcing safe duplicate advice."""
    finding = verified["findings"].get(category, {})
    for key, value in list(data.items()):
        if key in {"issue_type", "issues"}:
            continue
        if isinstance(value, str): data[key] = clean_text(value)
        elif isinstance(value, list):
            data[key] = list(dict.fromkeys(clean_text(line) for line in value if isinstance(line, str) and clean_text(line).strip("-• ")))
    prefix = {"English": "Possible contributing factors include: ", "Tamil": "சாத்தியமான காரணிகள்: ", "Tanglish": "Possible contributing factors include: "}[language]
    qualified = r"\b(?:may|might|could|possible|suggest|hypothes|unverified|not established|no issue-specific cause)\b|இருக்கலாம்|சாத்தியமான|நிறுவவில்லை|irukkalaam|aagalaam|establish pannala"
    data["why_it_happened"] = [line if re.search(qualified, line, re.I) else prefix + line for line in data["why_it_happened"]]
    if category == "duplicates" and finding.get("status") == "detected":
        data["corrective_actions"] = {
            "English": ["Review labels and metadata to confirm whether repetition is intentional.", "Retain a representative record where appropriate and remove only confirmed redundant entries; never remove every member of the group."],
            "Tamil": ["மீள்பதிவு நோக்கமுள்ளதா என்பதை உறுதிப்படுத்த குறிச்சொற்களையும் மேற்தரவையும் ஆய்வு செய்யவும்.", "தேவையான பிரதிநிதிப் பதிவைத் தக்கவைத்து உறுதியான தேவையற்ற நகல்களை மட்டும் நீக்கவும்; குழுவின் அனைத்துப் பதிவுகளையும் நீக்காதீர்கள்."],
            "Tanglish": ["Repetition intentional-aa-nu labels, metadata review panni confirm pannunga.", "Appropriate representative record-ai retain panni confirmed redundant entries mattum remove pannunga; group-la irukkura ella records-aiyum remove pannaadheenga."],
        }[language]
    if category == "missing_values" and finding.get("status") == "detected":
        impacts = []
        actions = []
        if finding.get("missing_text_records"):
            impacts.append({"English": "Missing selected training text or empty parsed lists cannot supply classification features; recover original content, never fabricate it.", "Tamil": "விடுபட்ட பயிற்சி உரை அல்லது காலிப் பட்டியல் வகைப்படுத்தலுக்கான அம்சங்களை அளிக்காது; அசல் தகவலை மீட்கவும், புனையாதீர்கள்.", "Tanglish": "Missing selected training text allathu empty parsed lists classification features kodukkaadhu; original content recover pannunga, fabricate pannaadheenga."}[language])
            actions.append({"English": "Recover selected training text from the original source; review unresolved empty inputs and never fabricate replacement text.", "Tamil": "அசல் மூலத்திலிருந்து பயிற்சி உரையை மீட்டு, தீராத காலி உரைகளை ஆய்வு செய்யவும்; மாற்று உரையைப் புனையாதீர்கள்.", "Tanglish": "Original source-lendhu training text recover panni unresolved empty inputs review pannunga; replacement text fabricate pannaadheenga."}[language])
        if finding.get("missing_label_records"):
            impacts.append({"English": "Missing labels prevent supervised training on those examples until reliable labels are obtained; do not guess them automatically.", "Tamil": "நம்பகமான குறிச்சொல் கிடைக்கும் வரை அந்த எடுத்துக்காட்டுகளில் மேற்பார்வைப் பயிற்சி செய்ய முடியாது; தானாக ஊகிக்காதீர்கள்.", "Tanglish": "Reliable labels kidaikkum varaikkum andha examples supervised training-ku use panna mudiyaadhu; automatic-a guess pannaadheenga."}[language])
            actions.append({"English": "Obtain verified labels through human annotation before using affected examples for supervised training; do not guess labels automatically.", "Tamil": "பாதிக்கப்பட்ட எடுத்துக்காட்டுகளை மேற்பார்வைப் பயிற்சிக்குப் பயன்படுத்தும் முன் மனிதக் குறியீட்டில் உறுதியான குறிச்சொற்களைப் பெறவும்.", "Tanglish": "Affected examples supervised training-ku use panna munnaadi human annotation moolam verified labels vaangunga; automatic label guessing vendaam."}[language])
        if finding.get("missing_metadata_cells"):
            impacts.append({"English": "Metadata gaps affect only tasks requiring those fields. Available text and labels may still be usable; optional-field requirements must be specified separately.", "Tamil": "அந்தப் புலங்கள் தேவைப்படும் பணிகளையே மேற்தரவு இடைவெளிகள் பாதிக்கும். உள்ள உரையும் குறிச்சொற்களும் பயன்படலாம்; விருப்பப் புலத் தேவைகளைத் தனியாக வரையறுக்கவும்.", "Tanglish": "Andha fields thevaippadum tasks-ai mattum metadata gaps paadhikkum. Available text, labels usable-a irukkalaam; optional field requirements thaniya specify pannanum."}[language])
            actions.append({"English": "Decide which metadata fields the task requires; retain usable text and labels when missing fields are optional, and recover required metadata from its source.", "Tamil": "பணிக்குத் தேவையான மேற்தரவுப் புலங்களைத் தீர்மானித்து, விருப்பப் புலங்கள் விடுபட்டாலும் பயன்படும் உரையையும் குறிச்சொற்களையும் பாதுகாக்கவும்.", "Tanglish": "Task-ku required metadata fields decide pannunga; optional fields missing-na usable text, labels retain panni required metadata-ai source-lendhu recover pannunga."}[language])
        if impacts: data["machine_learning_impact"] = impacts
        if actions: data["corrective_actions"] = actions
    if finding.get("status") == "detected":
        choices = data["preventive_measures"][:3]
        for line in reversed(preventive_advice(category, language, finding)):
            if len(choices) >= 2: break
            if line.casefold() not in {s.casefold() for s in choices}: choices.append(line)
        data["preventive_measures"] = choices
    if category == "summary":
        for child in data.get("issues", []): polish_narrative(child, child["issue_type"], language, verified)
    return data


def guidance(category, language, evidence):
    from .ai_evidence import needs_narrative, TITLES, CATEGORIES, exact_only_text, verified_observations, executive_summary
    summary, cause, action, prevention = GUIDANCE[language][category]
    common = {
        "English": ("Use the verified metrics below; observed checks do not establish the cause.", "Unresolved findings may reduce usable data or distort representation.", "Potential model bias or unreliable evaluation needs task-specific validation; no accuracy gain is established.", "After reviewed corrections, rerun analysis and compare affected records; preserve earlier exports.", "Not Evaluated: cross-split leakage cannot be determined without a selected split column."),
        "Tamil": ("கீழேயுள்ள உறுதியான அளவீடுகளைப் பாருங்கள்; அவை காரணத்தை நிரூபிக்கவில்லை.", "தீர்க்கப்படாத சிக்கல்கள் பயன்படும் தரவையும் அதன் பிரதிநிதித்துவத்தையும் பாதிக்கலாம்.", "மாதிரி சார்பு அல்லது மதிப்பீட்டு நம்பகத்தன்மையைத் தனியாகச் சரிபார்க்க வேண்டும்; துல்லிய மேம்பாடு நிரூபிக்கப்படவில்லை.", "மனித ஆய்வுக்குப் பின் பரிசோதனையை மீண்டும் இயக்கி பதிவுகளை ஒப்பிடுங்கள்; பழைய ஏற்றுமதிகளைப் பாதுகாக்கவும்.", "Not Evaluated: பிரிவுப் புலம் தேர்ந்தெடுக்கப்படாததால் பிரிவுகளுக்கு இடையிலான தரவுக் கசிவைத் தீர்மானிக்க முடியாது."),
        "Tanglish": ("Keezhe verified metrics paarunga; check result cause-ai prove pannaadhu.", "Unresolved findings usable data allathu representation-ai paadhikkalaam.", "Model bias matrum evaluation reliability-ku task-specific validation thevai; accuracy gain prove aagala.", "Human review-kku piragu analysis rerun panni records compare pannunga; old exports-ai preserve pannunga.", "Not Evaluated: split column select pannadhadhaal cross-split leakage-ai determine panna mudiyaadhu."),
    }[language]
    if category in {"leakage", "summary"} and not evidence["leakage_evaluated"]:
        summary = common[4] + " " + summary
    finding = evidence["findings"].get(category, {})
    if category == "similar" and finding.get("exact_only"):
        summary = exact_only_text(finding, language)
    if finding.get("status") == "clear":
        summary = {"English": "No issues detected by this evaluated check. Review other checks and their limitations separately.", "Tamil": "இந்த மதிப்பீட்டில் சிக்கல்கள் கண்டறியப்படவில்லை. பிற பரிசோதனைகளையும் அவற்றின் வரம்புகளையும் தனியாக ஆய்வு செய்யுங்கள்.", "Tanglish": "Indha evaluated check-la issues detect aagala. Matra checks matrum limitations-ai thaniya review pannunga."}[language]
    out = {"title": TITLES[language][CATEGORIES.index(category)] if category != "summary" else {"English": "Dataset guidance", "Tamil": "தரவுத்தொகுப்பு வழிகாட்டுதல்", "Tanglish": "Dataset vazhikaattal"}[language],
            "summary": summary, "why_it_happened": [cause], "evidence_explanation": verified_observations(evidence, category, language),
            "dataset_impact": [common[1]], "machine_learning_impact": [common[2]],
            "corrective_actions": [action], "preventive_measures": [prevention], "verification_steps": [common[3]]}
    impacts = {
        "English": (
            "Unintentional repetition can overweight examples and encourage memorization. Related text across splits can bias evaluation.",
            "Merging similarity candidates without checking meaning, negation and numbers can erase useful training distinctions.",
            "Empty selected text cannot supply features to a text classifier. Missing metadata affects tasks requiring those fields; never fabricate lyrics.",
            "Confirmed overlap can inflate evaluation results and hide poor generalization. An unevaluated check cannot establish leakage safety.",
            "Conflicting target labels give inconsistent training signals and make evaluation harder to interpret.",
            "Accuracy alone can hide poor minority-class predictions. Macro F1 and per-class recall give each class visibility; balancing gains require validation.",
            "Inconsistent representation can fragment matches or alter tokenization. Preserve meaningful Tamil characters and original text.",
            "Merging legitimate Tamil, Tanglish or English variations can erase meaning and cultural nuance; multilingual human review is essential."),
        "Tamil": (
            "தேவையற்ற மீள்பதிவுகள் சில எடுத்துக்காட்டுகளுக்கு அதிக எடை அளிக்கலாம். பிரிவுகளுக்கு இடையிலான தொடர்புள்ள உரைகள் மதிப்பீட்டைச் சார்புடையதாக்கலாம்.",
            "பொருள், மறுப்பு மற்றும் எண் வேறுபாடுகளைச் சரிபார்க்காமல் இணைத்தால் பயிற்சிக்குத் தேவையான வேறுபாடுகள் அழியலாம்.",
            "காலியான தேர்ந்தெடுத்த உரை வகைப்படுத்தலுக்கான அம்சங்களை அளிக்காது. விடுபட்ட மேற்தரவு தேவைப்படும் பணிகளைப் பாதிக்கும்; பாடல் வரிகளைப் புனையாதீர்கள்.",
            "உறுதியான பிரிவு ஒற்றுமை மதிப்பீட்டை மிகைப்படுத்தலாம். மதிப்பிடாத பரிசோதனை பாதுகாப்பை நிரூபிக்காது.",
            "முரண்படும் குறிச்சொற்கள் பயிற்சிக்கு முரணான தகவலை அளித்து மதிப்பீட்டை விளக்குவதைக் கடினமாக்கலாம்.",
            "ஒட்டுமொத்த accuracy குறைவான வகுப்புகளின் தவறுகளை மறைக்கலாம். Macro F1 மற்றும் வகுப்பு வாரியான recall உதவும்; சமநிலைப்படுத்தலின் பலனைத் தனியாகச் சரிபார்க்க வேண்டும்.",
            "சீரற்ற வடிவமைப்பு பொருத்தத்தையும் tokenization-ஐயும் பாதிக்கலாம். பொருளுள்ள தமிழ் எழுத்துகளையும் அசல் உரையையும் பாதுகாக்கவும்.",
            "இயல்பான மொழி வேறுபாடுகளை இணைத்தால் பொருளும் பண்பாட்டு நுணுக்கமும் அழியலாம்; மொழி அறிந்தவரின் ஆய்வு அவசியம்."),
        "Tanglish": (
            "Unwanted repetition sila examples-ku adhiga weight kodukkalaam. Related text splits-ai cross pannina evaluation bias varalaam.",
            "Meaning, negation, numbers check pannaama merge pannina useful training differences azhiyalaam.",
            "Empty selected text classifier-ku features kodukkaadhu. Missing metadata adhai use pannum tasks-ai paadhikkum; lyrics-ai fabricate pannaadheenga.",
            "Confirmed overlap evaluation-ai inflate pannalaam. Evaluate pannaadha check leakage safety-ai prove pannaadhu.",
            "Conflicting labels inconsistent training signals kodukkum; evaluation interpret panna kashtamaagum.",
            "Accuracy mattum minority-class mistakes-ai maraikkalaam. Macro F1 matrum per-class recall useful; balancing improvement-ai thaniya validate pannunga.",
            "Inconsistent representation matches matrum tokenization-ai paadhikkalaam. Meaningful Tamil characters matrum original text-ai preserve pannunga.",
            "Legitimate language variations-ai merge pannina meaning matrum cultural nuance azhiyalaam; multilingual human review thevai."),
    }
    if category != "summary":
        out["machine_learning_impact"] = [impacts[language][CATEGORIES.index(category)]]
    if finding.get("status") in {"clear", "not_evaluated"}:
        out["why_it_happened"] = [{"English": "No issue-specific cause is established by this check. Do not infer a problem from potential severity alone.", "Tamil": "இந்தப் பரிசோதனை சிக்கலுக்கான காரணத்தை நிறுவவில்லை. சாத்தியமான தீவிரத்தை மட்டும் வைத்து சிக்கல் இருப்பதாகக் கருதாதீர்கள்.", "Tanglish": "Indha check cause-ai establish pannala. Potential severity mattum vechu issue irukku-nu assume pannaadheenga."}[language]]
    if finding.get("status") == "clear":
        out["corrective_actions"] = [{"English": "No corrective action is indicated by this check. Preserve records and review other findings separately.", "Tamil": "இந்தப் பரிசோதனை திருத்தத்தைப் பரிந்துரைக்கவில்லை. பதிவுகளைப் பாதுகாத்து பிற முடிவுகளைத் தனியாக ஆய்வு செய்யுங்கள்.", "Tanglish": "Indha check correction-ai indicate pannala. Records preserve panni matra findings-ai thaniya review pannunga."}[language]]
    if finding.get("status") == "not_evaluated" and category != "leakage":
        out["summary"] = {"English": "Not Evaluated: the required input or configuration was unavailable for this check.", "Tamil": "Not Evaluated: தேவையான உள்ளீடு அல்லது அமைப்பு கிடைக்காததால் இந்தப் பரிசோதனை மதிப்பிடப்படவில்லை.", "Tanglish": "Not Evaluated: required input allathu configuration kidaikkaadhadhaal indha check evaluate aagala."}[language]
    if category == "similar" and finding.get("exact_only"):
        out["why_it_happened"] = [GUIDANCE[language]["duplicates"][1]]
    if category == "leakage" and not finding.get("evaluated"):
        out["corrective_actions"] = [{"English": "Select a real split column and rerun analysis before deciding whether any cross-split records require removal.", "Tamil": "உண்மையான பிரிவுப் புலத்தைத் தேர்ந்தெடுத்து மீண்டும் மதிப்பீடு செய்த பிறகே பதிவுகளை நீக்குவது பற்றித் தீர்மானிக்கவும்.", "Tanglish": "Real split column select panni analysis rerun pannunga; adhukku piragu dhaan removal thevaiyaa-nu decide pannunga."}[language]]
    if category == "summary":
        out["summary"] = executive_summary(evidence, language)
        out["issues"] = [{"issue_type": name, **guidance(name, language, dict(evidence, issue_type=name, findings={name: finding}))}
                         for name, finding in evidence["findings"].items() if needs_narrative(finding)]
        if out["issues"]:
            for key in ("why_it_happened", "corrective_actions", "preventive_measures", "machine_learning_impact"):
                out[key] = list(dict.fromkeys(line for child in out["issues"] for line in child[key]))[:5]
    elif finding.get("status") == "detected":
        out["preventive_measures"] = preventive_advice(category, language, finding)
    return polish_narrative(out, category, language, evidence)
