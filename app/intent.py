"""Rule-based understanding for colloquial Tamil and Hindi speech.

Everything here works on the raw transcript Chrome's SpeechRecognition gives us
(Devanagari, Tamil script, digits, or romanised text when typed). An optional
LLM seam (`llm_intent`) is used only when LLM_API_KEY is set and the rules fail.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
import urllib.request

# --------------------------------------------------------------------------- #
# Normalisation / tokenising
# --------------------------------------------------------------------------- #

_DEV_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")
_TA_DIGITS = str.maketrans("௦௧௨௩௪௫௬௭௮௯", "0123456789")
_SPLIT = re.compile(r"[\s,.!?।॥\-–—:;\"()\[\]/]+")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "").lower()
    text = text.translate(_DEV_DIGITS).translate(_TA_DIGITS)
    # Collapse spelling variants Chrome produces: हाँ/हां, ज़/ज
    text = text.replace("ँ", "ं").replace("़", "")
    text = text.replace("’", "'").replace("‘", "'")
    return text.strip()


def tokens(text: str) -> list[str]:
    return [t.strip("'") for t in _SPLIT.split(normalize(text)) if t.strip("'")]


def _norm_all(words):
    return [normalize(w) for w in words]


def _hit(toks: list[str], exact=(), prefix=(), phrases=()) -> int:
    joined = " " + " ".join(toks) + " "
    n = 0
    for t in toks:
        if t in exact:
            n += 1
        elif any(t.startswith(p) for p in prefix):
            n += 1
    for p in phrases:
        if p in joined:
            n += 1
    return n


# --------------------------------------------------------------------------- #
# Language detection
# --------------------------------------------------------------------------- #

HI_EXACT = set(_norm_all("""
मेरा मेरी मेरे मुझे मुझको हमें हमारा नहीं नही है हैं था थी क्या कौन कौनसी कोई आई आया आयी
मिला मिली मिलेगा मिलेगी सकता सकती योजना हाँ जी उम्र साल ज़मीन जमीन खेत बताइए बताओ हूँ हूं
कितना कितनी पैसा पैसे सरकारी मदद और भी बस ठीक सही गलत चाहिए रुकी बंद
mera meri mere mujhe nahi nahin hai hain kya kaun aayi aaya mila mili milega yojana haan ji
umar umr saal zameen jameen khet paisa madad chahiye theek sahi galat
""".split()))
# Tamil words as Chrome's hi-IN recogniser tends to spell them (Devanagari)
HI_SCRIPT_TAMIL = _norm_all("वरल इल्ल एन्न एनक्कु वेणुम किडैक्कुम आमा पोदुम".split())

TA_PREFIX = _norm_all("""
என் எனக்கு எனது இல்ல வரல வரவில்லை என்ன கிடைக்கும் கிடைக்குமா திட்ட உதவி ஆமா ஆமாம் சரி
வயசு வயது நிலம் இருக்கு இருக்கிற வேண்டும் வேணும் பணம் சொல்லுங்க பென்ஷன் பென்சன் ஓய்வூதிய
போதும் முடிஞ்ச நான் எங்க அரசு
""".split())
TA_EXACT = set(_norm_all("""
en enakku illa illai varala varalai enna kidaikkum thittam udhavi udavi aama aamam sari seri
vayasu vayadhu nilam irukku venum vendum panam podhum pothum
""".split()))
# Hindi words as Chrome's ta-IN recogniser tends to spell them (Tamil script)
TA_SCRIPT_HINDI = _norm_all("நஹி நஹீ மேரா மேரி க்யா ஹை ஹான் முஜே".split())


def script_lang(text: str) -> str | None:
    dev = sum(1 for c in text if "ऀ" <= c <= "ॿ")
    tam = sum(1 for c in text if "஀" <= c <= "௿")
    if dev == tam == 0:
        return None
    return "hi" if dev > tam else "ta"


def detect_language(text: str) -> tuple[str | None, bool]:
    """Return (lang, strong). strong=True when backed by real word evidence."""
    toks = tokens(text)
    # Cross-script hits count for the language actually *spoken*.
    hi = _hit(toks, exact=HI_EXACT) + _hit(toks, prefix=TA_SCRIPT_HINDI)
    ta = _hit(toks, exact=TA_EXACT, prefix=TA_PREFIX) + _hit(toks, prefix=HI_SCRIPT_TAMIL)
    if hi > ta:
        return "hi", True
    if ta > hi:
        return "ta", True
    if hi and ta:  # tie with evidence on both sides: trust the script
        return script_lang(text), True
    return script_lang(text), False


def language_choice(text: str) -> str | None:
    """Answer to 'Tamil or Hindi?'."""
    n = normalize(text)
    ta = any(w in n for w in ("तमिल", "tamil", "தமிழ்", "டமில்"))
    hi = any(w in n for w in ("हिंदी", "हिन्दी", "hindi", "இந்தி", "ஹிந்தி", "ஹிந்தி"))
    if ta and not hi:
        return "ta"
    if hi and not ta:
        return "hi"
    return None


# --------------------------------------------------------------------------- #
# Intent
# --------------------------------------------------------------------------- #

PENSION_EXACT = set(_norm_all("पेंशन पेन्शन पैंशन पेंसन pension pensions penshan pinshan".split()))
PENSION_PREFIX = _norm_all("பென்ஷன் பென்சன் ஓய்வூதிய பெஞ்சன்".split())
STATUS_PHRASES = _norm_all([
    " नहीं आई", " नहीं आया", " नहीं आयी", " नहीं मिली", " नहीं मिला", " रुक", " बंद ",
    " स्टेटस", " कब आएगी", " कब आएगा", " अटक",
    " nahi aayi", " nahi aaya", " nahi mili", " ruk", " band ", " status", " kab aayegi",
    " வரல", " வரவில்லை", " வரலை", " நின்னு", " நின்று", " நிறுத்த", " ஸ்டேட்டஸ்", " நிலை ",
    " varala", " varalai", " varavillai", " ninnu",
    " didn't come", " did not come", " not come", " hasn't come", " has not come", " not received",
    " didn't get", " did not get", " not credited", " stopped", " status", " not paid", " missing",
])
ELIG_EXACT = set(_norm_all("""
योजना योजनाएं योजनाओं स्कीम स्कीम्स स्कीमें मदद हेल्प सहायता लाभ फायदा हक सुविधा
yojana scheme schemes madad sahayata labh fayda claim help benefit benefits
thittam udhavi udavi kidaikkum salugai
""".split()))
ELIG_PREFIX = _norm_all("திட்ட உதவி ஸ்கீம் கிடைக்கும் கிடைக்குமா சலுகை நலத்திட்ட".split())
ELIG_PHRASES = _norm_all([" क्या मिल", " मिल सकत", " मिलेगा", " मिलेगी", " kya mil", " mil sakta",
                          " eligible", " entitled", " what can i get", " what can i claim", " apply for",
                          " what help", " government help", " welfare"])


# Complaint tracking. A "complaint" word on its own is enough; an "application" word also needs a
# tracking word, so "I want to apply / application for a scheme" still goes to eligibility.
# Plain "status" / "स्थिति" / "நிலை" without one of these words stays with the pension flow.
COMPLAINT_EXACT = set(_norm_all("""
शिकायत शिकायतों शिकायतें टिकट
complaint complaints complain grievance grievances ticket reference ref shikayat shikaayat pugar pugaar pukar
""".split()))
# Prefixes also catch suffixed forms ("कंप्लेंट्स", "கம்ப்ளைண்ட்டை"). Includes how Chrome's hi-IN / ta-IN
# recognisers spell the English words "complaint" and "reference" in Devanagari / Tamil script.
COMPLAINT_PREFIX = _norm_all("""
कंप्लेंट कम्प्लेंट कम्प्लेन्ट कंप्लेन्ट कंप्लेन कम्प्लेन रेफरेंस रेफ्रेंस रेफरेन्स
புகார் புகா குறைதீர் கம்ப்ளைண்ட் கம்ப்ளெய்ண்ட் கம்ப்ளெயின்ட் கம்ப்ளெயிண்ட் கம்ப்ளைன்ட் ரெஃபரன்ஸ் ரெபரன்ஸ் டிக்கெட்
""".split())
APPLICATION_EXACT = set(_norm_all("आवेदन अर्ज़ी अर्जी application applications avedan aavedan arzi arji vinnappam".split()))
APPLICATION_PREFIX = _norm_all("விண்ணப்ப மனு".split())
TRACK_EXACT = set(_norm_all("""
स्थिति स्टेटस स्टेट्स ट्रैक ट्रेक चेक अपडेट कहां
status track tracking check happened update progress where sthiti stithi nilai
""".split()))
TRACK_PREFIX = _norm_all("நிலை ஸ்டேட்டஸ் ஸ்டேடஸ் ட்ராக் டிராக் செக் அப்டேட் எங்க என்னாச்சு".split())
TRACK_PHRASES = _norm_all([" क्या हुआ", " kya hua", " என்ன ஆச்சு", " என்ன ஆனது", " enna aachu",
                           " what happened", " any news"])


# Only someone who already filed has a reference / ticket / complaint number, so these mean "track".
REF_EXACT = set(_norm_all("टिकट नंबर नम्बर ticket reference ref number".split()))
REF_PREFIX = _norm_all("रेफरेंस रेफ्रेंस रेफरेन्स ரெஃபரன்ஸ் ரெபரன்ஸ் டிக்கெட் நம்பர் எண்".split())
# Filing a new complaint ("complain" the verb, "शिकायत करनी है", "புகார் கொடுக்கணும்").
FILE_EXACT = set(_norm_all("""
दर्ज रजिस्टर फाइल नई नया नयी करनी करना करवानी करवाना लिखवानी लिखवाना
file lodge raise new register make complain darj naya nayi karna karni karwani pudhiya
""".split()))
FILE_PREFIX = _norm_all("regist दर्ज பதிவு புதிய ரெஜிஸ்டர் பைல் ஃபைல் கொடு கொடுக்க".split())
FILE_PHRASES = _norm_all([" புகார் செய்", " புகார் பண்ண", " கம்ப்ளைண்ட் பண்ண", " கம்ப்ளைண்ட் செய்"])


def _track_signal(toks: list[str]) -> bool:
    return bool(_hit(toks, exact=TRACK_EXACT | REF_EXACT, prefix=TRACK_PREFIX + REF_PREFIX,
                     phrases=TRACK_PHRASES) or any(len(d) >= 4 for d in re.findall(r"\d+", " ".join(toks))))


def _file_signal(toks: list[str]) -> bool:
    return bool(_hit(toks, exact=FILE_EXACT, prefix=FILE_PREFIX, phrases=FILE_PHRASES))


def complaint_intent(text: str) -> str | None:
    """'file_complaint' | 'track_status' | 'complaint' (complaint word, unclear which) | None.

    A track word (status/check/track, a reference/number word, or digits) beats a file word, so
    "status of the complaint I registered" is tracking. Plain "status" with no complaint word is
    left to the pension flow."""
    toks = tokens(text)
    complaint = _hit(toks, exact=COMPLAINT_EXACT, prefix=COMPLAINT_PREFIX)
    application = _hit(toks, exact=APPLICATION_EXACT, prefix=APPLICATION_PREFIX)
    track = _track_signal(toks)
    if complaint:
        if track:
            return "track_status"
        return "file_complaint" if _file_signal(toks) else "complaint"
    if application and _hit(toks, exact=TRACK_EXACT, prefix=TRACK_PREFIX, phrases=TRACK_PHRASES):
        return "track_status"
    return None


def complaint_choice(text: str) -> str | None:
    """Answer to 'file a new complaint, or check an existing one?'."""
    toks = tokens(text)
    if _track_signal(toks) or _hit(toks, exact=set(_norm_all("old existing पुरानी पुराना पहले".split())),
                                   prefix=_norm_all("பழைய முன்பு ஏற்கனவே".split())):
        return "track_status"
    if _file_signal(toks):
        return "file_complaint"
    return None


def is_track_status(text: str) -> bool:
    return complaint_intent(text) == "track_status"


def classify_intent(text: str) -> str | None:
    toks = tokens(text)
    if not toks:
        return None
    complaint = complaint_intent(text)  # before pension: "status of my pension complaint" is a complaint
    if complaint:
        return complaint
    pension = _hit(toks, exact=PENSION_EXACT, prefix=PENSION_PREFIX)
    status = _hit(toks, phrases=STATUS_PHRASES)
    elig = _hit(toks, exact=ELIG_EXACT, prefix=ELIG_PREFIX, phrases=ELIG_PHRASES)
    if status:
        return "pension"
    if elig:
        return "eligibility"
    if pension:
        return "pension"
    return None


# --------------------------------------------------------------------------- #
# Yes / No / Done
# --------------------------------------------------------------------------- #

NO_EXACT = set(_norm_all("""
नहीं नही नहि ना न गलत मत नको
nahi nahin nai na galat mat no nope not wrong don't dont illa illai vendam venam thappu
""".split()))
NO_PREFIX = _norm_all("இல்ல வேண்டா வேணா தப்பு கிடையாது".split())
YES_EXACT = set(_norm_all("""
हाँ हां हा हाँजी हांजी जी ठीक सही बिल्कुल बिलकुल करो कीजिए चाहिए है हैं ओके
haan han ha haanji ji theek thik sahi bilkul karo chahiye hai
yes yeah yep ok okay sure correct right please proceed aama aamam aamaa sari seri venum irukku
""".split()))
YES_PREFIX = _norm_all("ஆமா ஆம் சரி ஓகே பண்ணுங்க செய்யுங்க வேணும் வேண்டும் கண்டிப்பா இருக்கு இருக்கிற உண்டு".split())

DONE_EXACT = set(_norm_all("बस खत्म पूरा पूरे done finished finish bas podhum pothum mudinjathu avlo".split()))
DONE_PREFIX = _norm_all("போதும் முடிஞ்ச முடிந்த அவ்வளவு அவ்ளோ".split())
DONE_PHRASES = _norm_all([" हो गया", " ho gaya", " that's it", " that is it", " that's all", " that is all"])


def yes_no(text: str) -> bool | None:
    toks = tokens(text)
    if _hit(toks, exact=NO_EXACT, prefix=NO_PREFIX):
        return False  # "no" wins: "सही नहीं", "சரியில்லை"
    if _hit(toks, exact=YES_EXACT, prefix=YES_PREFIX):
        return True
    return None


def is_done(text: str) -> bool:
    return bool(_hit(tokens(text), exact=DONE_EXACT, prefix=DONE_PREFIX, phrases=DONE_PHRASES))


# --------------------------------------------------------------------------- #
# Numbers
# --------------------------------------------------------------------------- #

_DIGIT_WORDS = {
    "0": "शून्य जीरो ज़ीरो सिफर zero shunya sunya பூஜ்ஜியம் பூஜ்யம் சைபர் ஜீரோ poojyam",
    "1": "एक ek one ஒன்று ஒண்ணு ஒன்னு onnu ondru",
    "2": "दो do two இரண்டு ரெண்டு rendu irandu",
    "3": "तीन teen three மூன்று மூணு moonu moondru",
    "4": "चार char chaar four நான்கு நாலு naalu nangu",
    "5": "पांच पाँच panch paanch five ஐந்து அஞ்சு anju aindhu",
    "6": "छह छः छै chhe chhah six ஆறு aaru",
    "7": "सात saat seven ஏழு ezhu",
    "8": "आठ aath eight எட்டு ettu",
    "9": "नौ नो nau nine ஒன்பது ஒம்போது onbadhu ombodhu",
}
DIGIT_WORD = {normalize(w): d for d, ws in _DIGIT_WORDS.items() for w in ws.split()}

_HINDI_1_100 = """
एक दो तीन चार पांच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस
इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस
छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस
उनचास पचास इक्यावन बावन तिरेपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ
पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर
अठहत्तर उन्यासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे
बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे सौ
""".split()
HINDI_NUM = {normalize(w): i + 1 for i, w in enumerate(_HINDI_1_100)}
HINDI_NUM.update({normalize(w): n for w, n in [
    ("chalis", 40), ("pachas", 50), ("pachpan", 55), ("saath", 60), ("painsath", 65),
    ("sattar", 70), ("pachattar", 75), ("assi", 80), ("pachasi", 85), ("nabbe", 90),
]})

TA_TENS = [  # (standalone, combining prefix, value)
    ("பத்து", "பதின", 10), ("இருபது", "இருபத்", 20), ("முப்பது", "முப்பத்", 30),
    ("நாற்பது", "நாற்பத்", 40), ("ஐம்பது", "ஐம்பத்", 50), ("அறுபது", "அறுபத்", 60),
    ("எழுபது", "எழுபத்", 70), ("எண்பது", "எண்பத்", 80), ("தொண்ணூறு", "தொண்ணூற்", 90),
    ("நூறு", "நூற்", 100),
]
TA_UNIT_SUFFIX = [  # suffixes so fused forms like அறுபத்தைந்து (65) work
    ("ஒன்று", 1), ("ஒன்னு", 1), ("ஒண்ணு", 1), ("இரண்டு", 2), ("ரெண்டு", 2), ("மூன்று", 3),
    ("மூணு", 3), ("நான்கு", 4), ("நாலு", 4), ("ஐந்து", 5), ("தைந்து", 5), ("அஞ்சு", 5),
    ("ஆறு", 6), ("தாறு", 6), ("ஏழு", 7), ("தேழு", 7), ("எட்டு", 8), ("ஒன்பது", 9),
]


def digit_string(text: str) -> str:
    """All digits in spoken order: '9 8 7 6', 'नौ आठ सात छह', '98765 43210'."""
    out = []
    for t in tokens(text):
        if t.isdigit():
            out.append(t)
        elif t in DIGIT_WORD:
            out.append(DIGIT_WORD[t])
    return "".join(out)


def ref_digits(text: str) -> str:
    """Numerals said inside a sentence ('check complaint 452 189' -> '452189'); '' if fewer than 4.
    Only numerals, not number words, so 'file one complaint' / 'एक शिकायत' don't count."""
    d = "".join(re.findall(r"\d+", normalize(text)))
    return d if len(d) >= 4 else ""


def _tamil_number(tok: str) -> int | None:
    for word, prefix, val in TA_TENS:
        if tok.startswith(word):
            return val
        if tok.startswith(prefix):
            rest = tok[len(prefix):]
            for suf, u in TA_UNIT_SUFFIX:
                if rest.endswith(suf):
                    return val + u
            return val
    for suf, u in TA_UNIT_SUFFIX:
        if tok == suf:
            return u
    return None


EN_NUM = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split())}
EN_NUM.update({w: (i + 2) * 10 for i, w in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split())})
EN_NUM["hundred"] = 100


def parse_age(text: str) -> int | None:
    toks = tokens(text)
    for t in toks:
        if t.isdigit() and 1 <= int(t) <= 120:
            return int(t)
    if any(t in EN_NUM for t in toks):  # "sixty five"
        total = sum(EN_NUM[t] for t in toks if t in EN_NUM)
        return total if 1 <= total <= 120 else None
    total = 0
    for t in toks:
        if t in HINDI_NUM:
            return HINDI_NUM[t]
        n = _tamil_number(t)
        if n is not None:
            total += n  # "அறுபது ஐந்து" -> 65
    return total if 1 <= total <= 120 else None


# --------------------------------------------------------------------------- #
# Session report: trigger word, name, gender
# --------------------------------------------------------------------------- #

_REPORT = re.compile(r"\b(report|reports|pdf)\b|रिपोर्ट|रिपोट|पीडीएफ|ரிப்போர்ட்|ரிப்போட்|அறிக்கை", re.I)


def is_report(text: str) -> bool:
    return bool(_REPORT.search(text or ""))


_NAME_LEAD = re.compile(
    r"^\s*(?:(?:my|the)\s+name\s+is|name\s+is|name|i\s+am|i'm|this\s+is|it\s+is|it's|"
    r"मेरा\s+नाम|नाम|मैं|என்\s+பெயர்|என்\s+பேரு|என்னோட\s+பேரு|பெயர்|பேரு|நான்)\s*[:,-]?\s*", re.I)
_NAME_TAIL = re.compile(r"\s*(?:है|हूँ|हूं|हैं|ஆகும்|தான்|ங்க)\s*$")


def parse_name(text: str) -> str:
    """'my name is lakshmi' -> 'Lakshmi'; 'मेरा नाम सीता है' -> 'सीता'; 'என் பெயர் முத்து' -> 'முத்து'."""
    name = re.sub(r"[.,!?।॥\"“”]+", " ", text or "").strip()
    name = _NAME_TAIL.sub("", _NAME_LEAD.sub("", name)).strip()
    name = re.sub(r"\s+", " ", name)[:40].strip()
    if not name or any(c.isdigit() for c in name):
        return ""
    return " ".join(w[:1].upper() + w[1:] if w.isascii() else w for w in name.split())


_FEMALE = re.compile(r"\b(woman|women|female|lady|girl|aurat|mahila|stree|stri|pen|ponnu)\b|"
                     r"महिला|औरत|स्त्री|लड़की|பெண்|பொண்ணு|லேடி", re.I)
_MALE = re.compile(r"\b(man|men|male|gent|gents|boy|purush|aadmi|mard|aan|aambala)\b|"
                   r"पुरुष|आदमी|मर्द|लड़का|ஆண்|ஆம்பள", re.I)
_OTHER = re.compile(r"\b(other|others|third|transgender|trans)\b|अन्य|ट्रांसजेंडर|किन्नर|"
                    r"மற்றவை|மற்ற|மூன்றாம்|திருநங்கை", re.I)


def parse_gender(text: str) -> str | None:
    t = text or ""
    if _OTHER.search(t):
        return "other"
    if _FEMALE.search(t):  # before male: "woman" contains "man" only as a substring, but be safe
        return "female"
    if _MALE.search(t):
        return "male"
    return None


# --------------------------------------------------------------------------- #
# Optional LLM seam
# --------------------------------------------------------------------------- #

def _api_key() -> str:
    key = os.getenv("LLM_API_KEY", "").strip()
    return "" if key.startswith("your-") else key  # .env.example placeholder = not set


def llm_status() -> str:
    if not _api_key():
        return "key not set"
    return f"enabled ({os.getenv('LLM_PROVIDER', 'anthropic')})"


def llm_intent(text: str) -> str | None:
    """Ask an LLM to classify intent. Returns None on any problem (no key, offline...)."""
    key = _api_key()
    if not key or not text.strip():
        return None
    provider = os.getenv("LLM_PROVIDER", "anthropic").lower()
    prompt = (
        "A user of an Indian welfare helpline said (Tamil or Hindi, maybe noisy transcript):\n"
        f"{text}\n\nReply with exactly one word: pension (asking about their own pension "
        "status/payment), eligibility (asking what schemes/help they can get), file_complaint "
        "(wants to register a new complaint), track_status (checking a complaint or application "
        "they already filed), or unknown."
    )
    try:
        if provider == "openai":
            req = urllib.request.Request(
                "https://api.openai.com/v1/chat/completions",
                data=json.dumps({
                    "model": os.getenv("LLM_MODEL", "gpt-4o-mini"),
                    "max_tokens": 5,
                    "messages": [{"role": "user", "content": prompt}],
                }).encode(),
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=4) as r:
                answer = json.load(r)["choices"][0]["message"]["content"]
        else:
            req = urllib.request.Request(
                "https://api.anthropic.com/v1/messages",
                data=json.dumps({
                    "model": os.getenv("LLM_MODEL", "claude-haiku-5-5"),
                    "max_tokens": 5,
                    "messages": [{"role": "user", "content": prompt}],
                }).encode(),
                headers={
                    "x-api-key": key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
            )
            with urllib.request.urlopen(req, timeout=4) as r:
                answer = json.load(r)["content"][0]["text"]
    except Exception:
        return None
    answer = answer.strip().lower()
    return answer if answer in ("pension", "eligibility", "file_complaint", "track_status") else None
