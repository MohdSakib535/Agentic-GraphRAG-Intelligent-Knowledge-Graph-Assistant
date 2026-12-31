"""Which language a question is written in, and which one the answer should use.

Three are supported: English, Hindi (Devanagari) and Hinglish (Hindi in Latin letters). Detection is a word count, not a
model call: it is instant, predictable and works offline.
"""

from __future__ import annotations

import re
from typing import Literal, cast

Language = Literal["en", "hi", "hinglish"]
LANGUAGES: tuple[Language, ...] = ("en", "hi", "hinglish")

_DEVANAGARI = re.compile(r"[\u0900-\u097F]")
_LATIN_WORD = re.compile(r"[a-z]+")

# Hindi words in Latin letters that are not English words. Look-alikes ("main", "to", "is", "par", "the", "kin", "hum")
# are left out on purpose: one of the words below is in practically every Hinglish question.
_HINGLISH = frozenset([
    "kaun", "kon", "kya", "kyaa", "kaise", "kaisa", "kaisi", "kahan", "kahaan", "kidhar", "kab", "kyun", "kyon",
    "kyu", "kisne", "kisko", "kise", "kisse", "kiska", "kiski", "kiske", "kis", "kitna", "kitne", "kitni", "kaunsa",
    "kaunsi", "kaunse", "konsa", "konsi", "konse", "hai", "hain", "hoon", "tha", "thi", "hota", "hoti", "hote",
    "hua", "hui", "hue", "raha", "rahi", "rahe", "karta", "karti", "karte", "karna", "karo", "karein", "karen",
    "kiya", "kiye", "gaya", "gayi", "gaye", "ka", "ki", "ke", "ko", "mein", "aur", "lekin", "nahi", "nahin",
    "batao", "bataiye", "bataye", "bataen", "batana", "bata", "samjhao", "samjhaiye", "samjhana", "dikhao",
    "dikhaiye", "chahiye", "wala", "wali", "wale", "waale", "yeh", "woh", "iska", "iski", "iske", "uska", "uski",
    "uske", "unka", "unki", "unke", "inka", "inki", "inke", "isme", "ismein", "usme", "usmein", "isko", "usko",
    "mujhe", "humein", "hamein", "hame", "apna", "apne", "apni", "saath", "liye", "baare", "jude", "juda", "judi",
    "kaam", "sabhi", "saare", "saari", "kuch", "koi", "kripya", "zara", "namaste", "namaskar", "shukriya",
    "dhanyavad", "dhanyawad", "accha", "acha", "theek", "jawab", "sawal",
])
_ENGLISH = frozenset([
    "who", "whom", "whose", "what", "which", "where", "when", "why", "how", "does", "did", "are", "was", "were",
    "of", "and", "or", "with", "for", "from", "that", "this", "these", "those", "has", "have", "can", "could",
    "should", "would", "will", "their", "his", "her", "its", "about", "tell", "show", "list", "give", "explain",
    "describe", "summarize", "summarise", "between", "by", "in", "on", "an", "find", "compare",
])
_ENGLISH_WEAK = frozenset(["is", "the", "do", "to", "a", "me", "us"])  # also Hindi words: only count when nothing else does

_NAMES: dict[str, Language] = {
    "hindi": "hi", "हिंदी": "hi", "हिन्दी": "hi", "hinglish": "hinglish", "हिंग्लिश": "hinglish",
    "english": "en", "angrezi": "en", "अंग्रेजी": "en", "अंग्रेज़ी": "en", "इंग्लिश": "en",
}
_NAME = "(" + "|".join(_NAMES) + ")"
_SAY = (r"(?:jawab\s+(?:do|dijiye|dena)|bata\s+do|batao|bataiye|bataye|batana|samjhao|samjhaiye|likho|likhiye|"
        r"जवाब\s+(?:दो|दीजिए|दीजिये)|बताओ|बताइए|बताइये|बताएं|समझाओ|समझाइए|समझाइये|लिखो)")
_IN = r"(?:mein|me|main|mai|में)"
_REQUESTS = (
    # "... answer in Hindi", "..., in Hindi please": needs the verb or a pause, so "Which files are in English?" is safe.
    re.compile(rf"(?:(?<=[?!।])\s?|\s?[,.;:()\-–]\s?|\s)(?:please\s+)?(?:answer|reply|respond)\s+(?:me\s+|it\s+)?in\s+"
               rf"{_NAME}(?:\s+please)?\s*[.?!)]*\s*$", re.I),
    re.compile(rf"(?:(?<=[?!।])\s?|\s?[,.;:(\-–]\s?)in\s+{_NAME}(?:\s+please)?\s*[.?!)]*\s*$", re.I),
    # "Explain Kafka in Hindi"
    re.compile(rf"(?<=\w)(?<!\bis)(?<!\bare)\s+in\s+{_NAME}(?:\s+please)?\s*[.?!]*\s*$", re.I),
    # "In Hindi: who manages Project Alpha?"
    re.compile(rf"^\s*(?:please\s+)?(?:(?:answer|reply|respond)\s+)?in\s+{_NAME}\s*[,:;\-–]\s*", re.I),
    # "... Hindi mein batao", "... हिंदी में बताओ"
    re.compile(rf"[\s,;]{{0,3}}(?<!\w){_NAME}\s+{_IN}(?!\w)\s*{_SAY}?", re.I),
)
_TELL_FIRST = re.compile(r"^\s*(?:please\s+)?(?:explain|describe|tell|summari[sz]e|write|give|say)\b", re.I)
# The whole message is the wish: "in English please", "ab Hindi mein batao".
_ONLY_REQUEST = (
    re.compile(rf"^\W*(?:(?:please|now|ok|okay|and|the|same|again|it|that|this|answer|reply|respond|say|tell|me|write|explain|"
               rf"repeat|give|translate|can|could|you)\s+)*(?:in|to|into)\s+{_NAME}(?:\s+(?:please|now|again))*\W*$", re.I),
    re.compile(rf"^\W*(?:(?:isko|ise|yeh|ye|yahi|same|wahi|please|ab|zara|mujhe|jawab|phir|fir|se|dobara|bhi|इसे|इसको|यह|यही|"
               rf"अब|मुझे|ज़रा|जवाब|फिर|से|दोबारा)\s+)*{_NAME}\s+{_IN}(?:\s+(?:bhi|भी))?(?:\s+{_SAY})?(?:\s+(?:please|na|ना))?"
               r"[^\w\u0900-\u097F]*$", re.I),
)


def detect_language(text: str) -> Language | None:
    """The language ``text`` is written in, or ``None`` when it gives no sign (for example only a name)."""
    if len(_DEVANAGARI.findall(text)) >= 2:
        return "hi"
    words = _LATIN_WORD.findall(text.casefold())
    hindi = sum(w in _HINGLISH for w in words)
    english = sum(w in _ENGLISH for w in words)
    if hindi and hindi >= english:
        return "hinglish"
    return "en" if english or any(w in _ENGLISH_WEAK for w in words) else None


def split_language_request(text: str) -> tuple[str, Language | None]:
    """Separate "answer in Hindi" from the question itself: ``("Who manages Alpha?", "hi")``.

    The request says how to answer, not what to look for, so it must not take part in the search. A message that is nothing
    but the request ("Hindi mein batao") leaves an empty question: the previous one is meant.
    """
    flat = " ".join(text.split())
    for pattern in _ONLY_REQUEST:
        if match := pattern.match(flat):
            return "", _NAMES[match.group(1).casefold()]
    for number, pattern in enumerate(_REQUESTS):
        match = pattern.search(flat)
        if match is None or (number == 2 and not _TELL_FIRST.match(flat)):
            continue
        rest = " ".join((flat[: match.start()] + " " + flat[match.end():]).split())
        if re.search(r"\w", rest):
            return rest, _NAMES[match.group(1).casefold()]
    return text, None


def answer_language(requested: str, message: str, previous: str | None = None) -> Language:
    """The language to answer in.

    What the message itself asks for ("answer in Hindi") wins, then the setting, then the language of the question. A
    message without any sign of a language ("Kafka?") continues in the language of the previous answer.
    """
    asked = split_language_request(message)[1]
    if asked:
        return asked
    if requested in LANGUAGES:
        return cast(Language, requested)
    return detect_language(message) or (cast(Language, previous) if previous in LANGUAGES else "en")
