"""
Multilingual Voice Transcript Parser for GramSaathi (Rural Finance Buddy).
Supports English, Hindi (Devanagari & Hinglish), Tamil (Script & Tanglish),
and Telugu (Script & Tenglish).
"""

from __future__ import annotations

import re
from typing import Dict, Any, Optional, Tuple

# Digit translation maps for Indic & Arabic scripts to ASCII digits
INDIC_DIGITS = str.maketrans(
    "०१२३४५६७८९"  # Devanagari (Hindi / Marathi)
    "௦௧௨௩௪௫௬௭௮௯"  # Tamil
    "౦౧౨౩౪౫౬౭౮౯"  # Telugu
    "೦೧೨೩೪೫೬೭೮೯"  # Kannada
    "൦൧൨൩൪൫൬൭൮൯"  # Malayalam
    "০১২৩৪৫৬৭৮৯"  # Bengali
    "૦૧૨૩૪૫૬૭૮૯"  # Gujarati
    "٠١٢٣٤٥٦٧٨٩", # Arabic
    "0123456789" * 8,
)

# Spoken number words (English, Hinglish, Hindi, Tanglish, Tamil, Tenglish, Telugu)
UNIT_WORDS: Dict[str, int] = {
    # English
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "thirty": 30,
    "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    # Hinglish
    "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4,
    "paanch": 5, "panch": 5, "chhe": 6, "che": 6, "saat": 7, "aath": 8, "nau": 9,
    "das": 10, "bees": 20, "tees": 30, "chalis": 40, "pachas": 50, "pachaas": 50,
    "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90,
    "dedh": 150, "dhai": 250, "adhai": 250, "sadhe": 0,
    # Hindi
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पांच": 5, "पाँच": 5,
    "छह": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10,
    "बीस": 20, "तीस": 30, "चालीस": 40, "पचास": 50, "साठ": 60,
    "सत्तर": 70, "अस्सी": 80, "नब्बे": 90,
    "डेढ़": 150, "ढाई": 250,
    # Tanglish / Tamil
    "onnu": 1, "rendu": 2, "moonu": 3, "naalu": 4, "anju": 5, "aaru": 6,
    "ezhu": 7, "ettu": 8, "ombathu": 9, "paththu": 10, "iruvathu": 20,
    "muppathu": 30, "naappathu": 40, "aimbathu": 50, "aruvathu": 60,
    "ezhuvathu": 70, "embathu": 80, "thonnooru": 90,
    "ainooru": 500, "ainnooru": 500, "munnooru": 300, "irunooru": 200,
    "naanooru": 400, "aarunooru": 600, "ezhunooru": 700, "ennooru": 800,
    "ஒன்று": 1, "இரண்டு": 2, "மூன்று": 3, "நான்கு": 4, "ஐந்து": 5,
    "ஆறு": 6, "ஏழு": 7, "எட்டு": 8, "ஒன்பது": 9, "பத்து": 10,
    "இருநூறு": 200, "முந்நூறு": 300, "நானூறு": 400, "ஐந்நூறு": 500,
    "அறுநூறு": 600, "எழுநூறு": 700, "எண்ணூறு": 800, "ஆயிரம்": 1000,
    # Tenglish / Telugu
    "okati": 1, "rendu": 2, "moodu": 3, "naalugu": 4, "aidu": 5,
    "aaru": 6, "edu": 7, "enimidi": 8, "tommidi": 9, "padi": 10,
    "iravai": 20, "muppai": 30, "nalabhai": 40, "yaabhai": 50,
    "vandalu": 100, "vanda": 100, "veyyi": 1000, "veyi": 1000,
    "ఒకటి": 1, "రెండు": 2, "మూడు": 3, "నాలుగు": 4, "ఐదు": 5,
    "ఆరు": 6, "ఏడు": 7, "ఎనిమిది": 8, "తొమ్మిది": 9, "పది": 10,
    "వంద": 100, "వందలు": 100, "వెయ్యి": 1000,
    # Kannada / Malayalam / Bengali / Gujarati / Marathi common hundreds
    "nooru": 100, "ainooru": 500, "munnooru": 300, "ಮುನೂರು": 300, "ಐನೂರು": 500, "ಇನ್ನೂರು": 200, "ಸಾವಿರ": 1000,
    "മുന്നൂറ്": 300, "അഞ്ഞൂറ്": 500, "ആയിരം": 1000, "ഇരുന്നൂറ്": 200,
    "পাঁচশো": 500, "পাঁচশ": 500, "তিনশো": 300, "দুশো": 200, "হাজার": 1000,
    "પાંચસો": 500, "ત્રણસો": 300, "બસો": 200, "હજાર": 1000,
    "पाचशे": 500, "तीनशे": 300, "दोनशे": 200,
    # Spanish / French / Swahili quick words
    "cien": 100, "quinientos": 500, "mil": 1000,
    "cent": 100, "mille": 1000,
    "mia": 100, "elfu": 1000, "tano": 5,
}

HUNDRED_WORDS = {
    "hundred", "sau", "sow", "सौ", "शे", "nooru", "noor", "நூறு", "vanda", "vandalu", "వంద", "వందలు",
    "ನೂರು", "നൂറ്", "শো", "শত", "સો", "cientos", "cent", "mia",
}
THOUSAND_WORDS = {
    "thousand", "hazaar", "hazar", "हजार", "हज़ार", "aayiram", "ஆயிரம்", "veyyi", "veyi", "vela", "velu", "వెయ్యి", "వేలు",
    "ಸಾವಿರ", "ആയിരം", "হাজার", "હજાર", "mil", "mille", "elfu",
}
SHORTHAND_K_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*k\b", re.IGNORECASE)

EMERGENCY_KEYWORDS = [
    "zarurat", "zaroorat", "paise ki zarurat", "paisa chahiye", "paise chahiye",
    "udhaar", "udhar", "karz", "emergency", "urgent", "hospital", "doctor",
    "dawai", "bimar", "beemar", "need money", "help money", "madad",
    "जरूरत", "ज़रूरत", "पैसा चाहिए", "पैसे चाहिए", "उधार", "कर्ज", "इमरजेंसी", "दवाई", "बीमार", "मदद",
    "गरज", "पैसे हवे", "तातडीचे", "कर्ज",
    "panam thevai", "avasaram", "kadan", "maruthuvam", "udavi",
    "பணம் தேவை", "அவசரம்", "கடன்", "மருத்துவம்", "உதவி",
    "dabbu avasaram", "dabbulu kavali", "appu", "aarogyam", "sahayam",
    "డబ్బు అవసరం", "డబ్బులు కావాలి", "అప్పు", "ఆరోగ్యం", "సహాయం",
    "ಹಣ ಬೇಕು", "ತುರ್ತು", "ಸಾಲ", "സഹായം", "പണം വേണം", "അടിയന്തിരം",
    "টাকা দরকার", "জরুরি", "ঋণ", "પૈસા જોઈએ", "તાત્કાલિક", "લોન",
    "necesito dinero", "emergencia", "urgente",
    "besoin d'argent", "urgence", "urgent",
    "طوارئ", "أحتاج مال", "فلوس", "عاجل",
    "nahitaji pesa", "dharura", "haraka",
]

GOAL_KEYWORDS = [
    "kharidni", "kharidna", "lena hai", "target", "goal", "sapna", "bachat",
    "cycle", "bicycle", "bike", "padhai", "school", "college", "beti", "shaadi",
    "dukaan", "dukan", "cart", "thela", "machine", "silai", "phone", "mobile",
    "खरीदनी", "खरीदना", "लक्ष्य", "साइकिल", "पढ़ाई", "बेटी", "शादी", "दुकान", "सिलाई",
    "vaanganum", "kanavu", "padippu", "kalyanam", "kadai", "saikil",
    "வாங்க", "கனவு", "படிப்பு", "திருமணம்", "கடை", "சைக்கிள்",
    "konali", "kala", "chaduvu", "pelli", "kottu", "saikil",
    "కొనాలి", "చదువు", "పెళ్లి", "షాప్", "సైకిల్",
    "ಸೈಕಲ್", "സൈക്കിൾ", "সাইকেল", "સાયકલ",
    "bicicleta", "ahorro", "meta", "vélo", "objectif", "دراجة", "هدف", "baiskeli", "lengo",
]

LOAN_KEYWORDS = [
    "loan", "mudra", "pmmy", "yojana", "scheme", "eligible", "eligibility",
    "yogya", "qarz", "interest", "byaj", "moneylender", "sahukar", "mahajan",
    "लोन", "मुद्रा", "योजना", "योग्य", "ब्याज", "साहूकार",
    "kadan", "vatti", "thittam", "கடன்", "வட்டி", "திட்டம்",
    "runam", "vaddi", "pathakam", "రుణం", "వడ్డీ", "పథకం",
]

SCORE_KEYWORDS = [
    "score", "health", "balance", "kitna", "total", "wallet", "savings",
    "कितना", "कुल", "स्कोर", "बचत", "बैलेंस",
    "evvalavu", "evalavu", "எவ்வளவு", "சேமிப்பு",
    "entha", "podupu", "ఎంత", "పొదుపు",
]

GOAL_PRESETS = [
    (["cycle", "bicycle", "साइकिल", "சைக்கிள்", "సైకిల్", "saikil"], "Cycle", 4500, "bicycle"),
    (["padhai", "school", "college", "beti", "पढ़ाई", "बेटी", "padippu", "படிப்பு", "chaduvu", "చదువు"], "Beti ki Padhai", 15000, "book"),
    (["dukaan", "dukan", "shop", "cart", "thela", "दुकान", "kadai", "கடை", "kottu", "షాప్"], "Chhoti Dukaan", 25000, "store"),
    (["silai", "machine", "सिलाई", "தையல்", "కుట్టు"], "Sewing Machine", 9000, "scissors"),
    (["phone", "mobile", "फोन", "मोबाइल", "போன்", "ఫోన్"], "Smartphone", 8000, "smartphone"),
    (["shaadi", "kalyanam", "pelli", "शादी", "திருமணம்", "పెళ్లి"], "Family Celebration", 30000, "heart"),
    (["cow", "buffalo", "goat", "gaay", "bhains", "बकरी", "गाय", "பசு", "ఆవు"], "Dairy / Livestock", 20000, "leaf"),
]

INCOME_KEYWORDS = [
    "mila", "mile", "mili", "kamaye", "kamaya", "kamai", "kaam", "majdoori",
    "dihadi", "mazdoori", "earned", "earn", "got", "income", "salary", "wage",
    "work", "aaj", "today", "rupaye", "rupees", "rupee", "rs", "inr", "paisa",
    "मिला", "मिले", "मिली", "कमाए", "कमाया", "काम", "मजदूरी", "दिहाड़ी", "रुपये", "आज",
    "kidaichathu", "kedaichathu", "sambalam", "kooli", "velai", "roobai", "ruba", "innikku",
    "கிடைத்தது", "சம்பளம்", "கூலி", "வேலை", "ரூபாய்", "இன்று",
    "vachayi", "vachindi", "sampaadinchanu", "kooli", "pani", "rupayalu", "ee roju", "eroju",
    "వచ్చాయి", "వచ్చింది", "కూలి", "పని", "రూపాయలు", "ఈరోజు",
]


def detect_language(text: str) -> str:
    """Detect script or code-mixed language hint."""
    if re.search(r"[\u0900-\u097F]", text):
        if any(w in text for w in ["रुपये", "मिले", "मिला", "काम", "जरूरत", "चाहिए"]):
            return "hi"
        if any(w in text for w in ["रुपये", "मिळाले", "गरज", "हवे", "पाचशे"]):
            return "mr"
        return "hi"
    if re.search(r"[\u0B80-\u0BFF]", text):
        return "ta"
    if re.search(r"[\u0C00-\u0C7F]", text):
        return "te"
    if re.search(r"[\u0C80-\u0CFF]", text):
        return "kn"
    if re.search(r"[\u0D00-\u0D7F]", text):
        return "ml"
    if re.search(r"[\u0980-\u09FF]", text):
        return "bn"
    if re.search(r"[\u0A80-\u0AFF]", text):
        return "gu"
    if re.search(r"[\u0600-\u06FF]", text):
        return "ar"
    low = text.lower()
    if any(w in low for w in ["kidaichathu", "roobai", "ruba", "innikku", "panam", "thevai", "velai", "vaanganum", "evvalavu"]):
        return "ta"
    if any(w in low for w in ["vachayi", "rupayalu", "ee roju", "eroju", "dabbu", "avasaram", "kavali", "konali", "entha"]):
        return "te"
    if any(w in low for w in ["necesito", "gané", "gane", "hoy", "dinero", "bicicleta"]):
        return "es"
    if any(w in low for w in ["gagné", "gagne", "aujourd'hui", "argent", "besoin", "vélo"]):
        return "fr"
    if any(w in low for w in ["leo", "pesa", "nilipata", "nahitaji", "baiskeli"]):
        return "sw"
    if any(w in low for w in ["aaj", "rupaye", "mila", "mile", "kaam", "kamaye", "zarurat", "kharidni", "chahiye", "kitna", "mera", "meri"]):
        return "hi"
    return "en"


def extract_amount(text: str) -> Optional[float]:
    """Extract rupee amount from numeric digits or spoken Indic/English words."""
    normalized = text.translate(INDIC_DIGITS)

    # Shorthand like "50k" or "1.5k"
    shorthand = SHORTHAND_K_RE.search(normalized)
    if shorthand:
        return round(float(shorthand.group(1)) * 1000, 2)

    # Direct numeric extraction (strip commas inside numbers)
    cleaned = re.sub(r"(?<=\d),(?=\d)", "", normalized)
    nums = re.findall(r"\d+(?:\.\d+)?", cleaned)
    if nums:
        # Ignore small standalone day markers like "2 din" if larger number exists
        values = [float(n) for n in nums]
        # Prefer the largest reasonable monetary value (>= 1)
        pos = [v for v in values if v > 0]
        if pos:
            return round(max(pos), 2)

    # Spoken word extraction
    tokens = re.findall(r"[\w\u0900-\u097F\u0B80-\u0BFF\u0C00-\u0C7F]+", normalized.lower())
    total = 0
    current = 0
    found = False

    for tok in tokens:
        if tok in THOUSAND_WORDS:
            base = current if current > 0 else 1
            total += base * 1000
            current = 0
            found = True
        elif tok in HUNDRED_WORDS:
            base = current if current > 0 else 1
            current = base * 100
            found = True
        elif tok in UNIT_WORDS:
            val = UNIT_WORDS[tok]
            if val >= 100:
                current += val
            else:
                current += val
            found = True

    result = total + current
    if found and result > 0:
        return float(result)
    return None


def extract_goal_info(text: str, amount: Optional[float]) -> Tuple[str, float, str]:
    """Infer goal title, suggested target amount, and icon from utterance."""
    low = text.lower()
    for keywords, title, default_amt, icon in GOAL_PRESETS:
        if any(k in low for k in keywords):
            return title, float(amount) if amount and amount >= 500 else float(default_amt), icon
    title = "Personal Goal"
    return title, float(amount) if amount and amount >= 100 else 5000.0, "target"


def parse_voice_utterance(transcript: str, preferred_lang: str = "hi") -> Dict[str, Any]:
    """
    Parse a spoken or typed utterance into structured intent + entities.
    Intents: 'income', 'emergency', 'goal', 'loan', 'score', 'unknown'
    """
    raw = (transcript or "").strip()
    if not raw:
        return {
            "transcript": "",
            "detected_lang": preferred_lang,
            "intent": "unknown",
            "amount": None,
            "confidence": 0.0,
            "note": "",
            "goal": None,
        }

    low = raw.lower()
    detected_lang = detect_language(raw)
    amount = extract_amount(raw)

    def matches(kw_list) -> bool:
        return any(k in low for k in kw_list)

    # Priority order: Emergency > Goal > Loan > Score > Income
    if matches(EMERGENCY_KEYWORDS):
        return {
            "transcript": raw,
            "detected_lang": detected_lang,
            "intent": "emergency",
            "amount": amount,
            "confidence": 0.94,
            "note": raw,
            "goal": None,
        }

    if matches(GOAL_KEYWORDS) and not (amount and amount <= 2000 and matches(INCOME_KEYWORDS)):
        title, target, icon = extract_goal_info(raw, amount)
        return {
            "transcript": raw,
            "detected_lang": detected_lang,
            "intent": "goal",
            "amount": target,
            "confidence": 0.91,
            "note": raw,
            "goal": {"title": title, "target_amount": target, "icon": icon},
        }

    if matches(LOAN_KEYWORDS):
        return {
            "transcript": raw,
            "detected_lang": detected_lang,
            "intent": "loan",
            "amount": amount,
            "confidence": 0.90,
            "note": raw,
            "goal": None,
        }

    if matches(SCORE_KEYWORDS) and amount is None:
        return {
            "transcript": raw,
            "detected_lang": detected_lang,
            "intent": "score",
            "amount": None,
            "confidence": 0.88,
            "note": raw,
            "goal": None,
        }

    if amount is not None and amount > 0:
        conf = 0.96 if matches(INCOME_KEYWORDS) else 0.82
        return {
            "transcript": raw,
            "detected_lang": detected_lang,
            "intent": "income",
            "amount": amount,
            "confidence": conf,
            "note": raw,
            "goal": None,
        }

    return {
        "transcript": raw,
        "detected_lang": detected_lang,
        "intent": "unknown",
        "amount": None,
        "confidence": 0.35,
        "note": raw,
        "goal": None,
    }
