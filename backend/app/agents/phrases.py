"""Everything the agent says in its own words, per language: fixed answers, prompt rules and sentences for graph facts."""

from __future__ import annotations

from typing import Any

from app.agents.state import INSUFFICIENT_EVIDENCE_ANSWER

DIRECT_ANSWER = (
    "Hi! I'm your knowledge-graph assistant. Ask me about the people, projects, technologies and documents "
    "in your uploaded knowledge base - for example \"Who manages Project Alpha?\" or \"What is Kafka?\"."
)

_INSUFFICIENT = {
    "en": INSUFFICIENT_EVIDENCE_ANSWER,
    "hi": "अपलोड किए गए दस्तावेज़ों में इतनी जानकारी नहीं है कि मैं इसका भरोसेमंद जवाब दे सकूँ।",
    "hinglish": "Upload kiye gaye documents mein itni jaankari nahi hai ki main iska bharosemand jawab de sakoon.",
}
_DIRECT = {
    "en": DIRECT_ANSWER,
    "hi": ("नमस्ते! मैं आपका knowledge-graph सहायक हूँ। अपने अपलोड किए हुए दस्तावेज़ों के लोगों, प्रोजेक्ट, टेक्नोलॉजी और फ़ाइलों "
           "के बारे में पूछिए, जैसे \"Project Alpha को कौन मैनेज करता है?\" या \"Kafka क्या है?\""),
    "hinglish": ("Namaste! Main aapka knowledge-graph assistant hoon. Apne upload kiye hue documents ke logon, projects, "
                 "technologies aur files ke baare mein poochiye, jaise \"Project Alpha ko kaun manage karta hai?\" ya "
                 "\"Kafka kya hai?\""),
}


def insufficient_answer(language: str) -> str:
    return _INSUFFICIENT.get(language, INSUFFICIENT_EVIDENCE_ANSWER)


def direct_answer(language: str) -> str:
    return _DIRECT.get(language, DIRECT_ANSWER)


def is_insufficient(answer: str) -> bool:
    return answer.strip() in _INSUFFICIENT.values()


def is_direct(answer: str) -> bool:
    return answer.strip() in _DIRECT.values()


# ------------------------------------------------------------------ prompts
_KEEP = (
    "- Keep the names of people, projects, products, technologies, companies and files exactly as the evidence writes them, "
    "in Latin letters. Keep numbers as digits and citations as [1].\n"
    "- INSUFFICIENT_EVIDENCE is a code word: never translate it."
)
ANSWER_RULES = {
    "en": "",
    "hi": "\n\nLanguage:\n- Write the answer in simple, everyday Hindi in Devanagari script.\n" + _KEEP,
    "hinglish": ("\n\nLanguage:\n- Write the answer in Hinglish: simple, everyday Hindi in Latin letters, with the common "
                 "English words people use at work (for example \"X, Y ko manage karte hain. [1]\").\n" + _KEEP),
}
LANGUAGE_NAMES = {"en": "English", "hi": "Hindi", "hinglish": "Hinglish (Hindi in Latin letters)"}
TRANSLATE_RULE = """

The question is written in Hindi or in Hinglish (Hindi in Latin letters).
- Write standalone_question in English: the documents and the graph are searched in English.
- Write names of people, projects, products, technologies, companies and files in Latin letters, spelled as in the list of
  entities found in the graph when they are the same ("प्रोजेक्ट अल्फा" is "Project Alpha").
- Leave out any wish about the language of the answer."""


# ------------------------------------------------------------------ template answers (no AI model)
_VERBS = {
    "en": {
        "MANAGES": "{s} manages {t}", "WORKS_ON": "{s} works on {t}", "WORKS_FOR": "{s} works for {t}",
        "USES": "{s} uses {t}", "BELONGS_TO": "{s} belongs to {t}", "REPORTS_TO": "{s} reports to {t}",
        "DEPENDS_ON": "{s} depends on {t}", "RELATED_TO": "{s} is related to {t}",
    },
    "hinglish": {
        "MANAGES": "{s}, {t} ko manage karte hain", "WORKS_ON": "{s}, {t} par kaam karte hain",
        "WORKS_FOR": "{s}, {t} ke liye kaam karte hain", "USES": "{s} mein {t} ka use hota hai",
        "BELONGS_TO": "{s}, {t} ka hissa hai", "REPORTS_TO": "{s}, {t} ko report karte hain",
        "DEPENDS_ON": "{s}, {t} par depend karta hai", "RELATED_TO": "{s} aur {t} aapas mein jude hue hain",
    },
    "hi": {
        "MANAGES": "{s}, {t} को मैनेज करते हैं", "WORKS_ON": "{s}, {t} पर काम करते हैं",
        "WORKS_FOR": "{s}, {t} के लिए काम करते हैं", "USES": "{s} में {t} का इस्तेमाल होता है",
        "BELONGS_TO": "{s}, {t} का हिस्सा है", "REPORTS_TO": "{s}, {t} को रिपोर्ट करते हैं",
        "DEPENDS_ON": "{s}, {t} पर निर्भर है", "RELATED_TO": "{s} और {t} आपस में जुड़े हुए हैं",
    },
}
_PERSON_USES = {"hinglish": "{s}, {t} ka use karte hain", "hi": "{s}, {t} का इस्तेमाल करते हैं"}
HEADINGS = {
    "en": ("Supporting facts:", "Related passage:"),
    "hinglish": ("Is jawab ke facts:", "Document mein likha hai:"),
    "hi": ("इस जवाब के तथ्य:", "दस्तावेज़ में लिखा है:"),
}


def fact_sentence(fact: dict[str, Any], language: str = "en") -> str:
    """A graph fact as a sentence without the full stop: "Rahul manages Project Alpha"."""
    relation = fact["relationship"]
    if relation == "USES" and fact.get("source_type") == "Person" and language in _PERSON_USES:
        pattern = _PERSON_USES[language]
    else:
        pattern = _VERBS.get(language, _VERBS["en"]).get(relation) or "{s} " + relation.lower().replace("_", " ") + " {t}"
    return pattern.format(s=fact["source"], t=fact["target"])


def full_stop(language: str) -> str:
    return "।" if language == "hi" else "."
