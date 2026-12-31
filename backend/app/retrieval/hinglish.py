"""Common Hindi and Hinglish question forms, put into the English that the rule-based analyser understands.

    "Project Alpha ko kaun manage karta hai?"      -> "Who manages Project Alpha?"
    "कौन से projects Kafka इस्तेमाल करते हैं?"          -> "Which projects use Kafka?"

With an AI model configured the model translates; this is the fallback when there is none (or it fails), and it gives the
model the entities it should look for. It is a phrase book, not a translator: words it does not know stay in the question,
and evidence that never mentions them is graded as insufficient, so a misunderstood question ends in "not enough
information" rather than in a wrong answer. Names have to be written in Latin letters, as they are in the graph.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.graph.schema import RELATION_CONSTRAINTS, EntityType, RelationType

# Devanagari spellings of the words below, and of English words that are usually typed in Devanagari.
_ROMAN = {
    "कौन": "kaun", "किसने": "kisne", "किसको": "kisko", "किसे": "kise", "किससे": "kisse", "किस": "kis", "किन": "kin",
    "किसका": "kiska", "किसकी": "kiski", "किसके": "kiske", "क्या": "kya", "कहाँ": "kahan", "कहां": "kahan", "कब": "kab",
    "क्यों": "kyon", "कैसे": "kaise", "कैसा": "kaise", "कैसी": "kaise", "कितने": "kitne", "कितना": "kitna", "कितनी": "kitni",
    "कौनसा": "kaunsa", "कौनसी": "kaunsi", "कौनसे": "kaunse", "सा": "sa", "सी": "si", "से": "se",
    "है": "hai", "हैं": "hain", "हो": "ho", "था": "tha", "थे": "the", "थी": "thi", "होता": "hota", "होती": "hoti", "होते": "hote",
    "हुआ": "hua", "हुई": "hui", "हुए": "hue", "रहा": "raha", "रही": "rahi", "रहे": "rahe", "करता": "karta", "करती": "karti",
    "करते": "karte", "करें": "karein", "करो": "karo", "किया": "kiya", "किए": "kiye", "किये": "kiye", "गया": "gaya", "गए": "gaye",
    "जाता": "jata", "जाती": "jati", "जाते": "jate", "का": "ka", "की": "ki", "के": "ke", "को": "ko", "ने": "ne", "में": "mein",
    "पर": "par", "पे": "par", "और": "aur", "तथा": "aur", "या": "ya", "भी": "bhi", "ही": "hi", "तो": "to", "लिए": "liye",
    "जो": "jo", "उन": "un", "इन": "in", "उस": "us", "इस": "is", "वह": "woh", "वो": "woh", "यह": "yeh", "ये": "yeh", "वे": "woh",
    "उसका": "uska", "उसकी": "uski", "उसके": "uske", "इसका": "iska", "इसकी": "iski", "इसके": "iske", "उनका": "unka",
    "उनकी": "unki", "उनके": "unke", "उसको": "usko", "इसको": "isko", "उसमें": "usmein", "इसमें": "ismein",
    "बताओ": "batao", "बताइए": "bataiye", "बताइये": "bataiye", "बताएं": "bataiye", "समझाओ": "samjhao", "समझाइए": "samjhao",
    "समझाइये": "samjhao", "दिखाओ": "dikhao", "बारे": "baare", "बीच": "beech", "मुझे": "mujhe", "सभी": "sabhi", "सारे": "saare",
    "काम": "kaam", "मैनेज": "manage", "प्रबंधन": "manage", "मैनेजर": "manager", "प्रबंधक": "manager", "लीड": "lead",
    "संभालता": "sambhalta", "संभालते": "sambhalta", "सँभालता": "sambhalta", "इस्तेमाल": "istemal", "उपयोग": "upyog",
    "प्रयोग": "prayog", "यूज़": "use", "यूज": "use", "रिपोर्ट": "report", "निर्भर": "nirbhar", "डिपेंड": "depend",
    "संबंध": "sambandh", "सम्बन्ध": "sambandh", "रिश्ता": "rishta", "जुड़े": "jude", "जुड़ा": "jude", "जुड़ी": "jude", "हिस्सा": "hissa",
    "स्थित": "sthit", "प्रोजेक्ट": "project", "प्रोजेक्ट्स": "projects", "परियोजना": "project", "परियोजनाएं": "projects",
    "टेक्नोलॉजी": "technology", "तकनीक": "technology", "तकनीकें": "technologies", "टूल": "tool", "टूल्स": "tools",
    "डेटाबेस": "database", "फ्रेमवर्क": "framework", "डिपार्टमेंट": "department", "विभाग": "department", "टीम": "team",
    "कंपनी": "company", "कम्पनी": "company", "लोग": "log", "लोगों": "log", "डेवलपर": "developer", "डेवलपर्स": "developers",
    "इंजीनियर": "engineer", "कर्मचारी": "employees", "नमस्ते": "namaste", "नमस्कार": "namaskar", "शुक्रिया": "shukriya",
    "धन्यवाद": "dhanyavad", "मदद": "madad", "आप": "aap", "तुम": "tum", "सकते": "sakte", "कर": "kar", "हाल": "haal",
}

_WHO, _WHOM, _WHICH, _WHAT, _WHERE, _WHEN, _WHY, _HOW, _COUNT = (
    "who", "whom", "which", "what", "where", "when", "why", "how", "count")
_QUESTION = {
    **dict.fromkeys(("kaun", "kon", "kisne"), _WHO), **dict.fromkeys(("kisko", "kise", "kisse", "kinko"), _WHOM),
    **dict.fromkeys(("kaunsa", "kaunsi", "kaunse", "konsa", "konsi", "konse", "kis", "kin"), _WHICH),
    **dict.fromkeys(("kya", "kyaa"), _WHAT), **dict.fromkeys(("kahan", "kahaan", "kidhar"), _WHERE), "kab": _WHEN,
    **dict.fromkeys(("kyun", "kyon", "kyu"), _WHY), **dict.fromkeys(("kaise", "kaisa", "kaisi"), _HOW),
    **dict.fromkeys(("kitna", "kitne", "kitni"), _COUNT),
}
_MANAGE, _WORK, _USE, _REPORT, _DEPEND, _RELATED, _PART = "manage", "work", "use", "report", "depend", "related", "part"
_RELATION = {
    **dict.fromkeys(("manage", "manages", "managed", "manager", "managers", "sambhalta", "sambhalte", "sambhalti",
                     "sambhal", "lead", "leads", "head", "owner", "boss", "incharge", "zimmedar", "jimmedar"), _MANAGE),
    **dict.fromkeys(("kaam", "work", "works", "working"), _WORK),
    **dict.fromkeys(("use", "uses", "used", "istemal", "istemaal", "istamal", "upyog", "prayog"), _USE),
    **dict.fromkeys(("report", "reports", "reporting"), _REPORT),
    **dict.fromkeys(("depend", "depends", "nirbhar"), _DEPEND),
    **dict.fromkeys(("jude", "juda", "judi", "judey", "connected", "related", "relation", "relationship", "rishta",
                     "sambandh", "connection", "link"), _RELATED),
    **dict.fromkeys(("hissa", "belong", "belongs", "shamil"), _PART),
}
_EDGE = {_MANAGE: RelationType.MANAGES, _WORK: RelationType.WORKS_ON, _USE: RelationType.USES,
         _REPORT: RelationType.REPORTS_TO, _DEPEND: RelationType.DEPENDS_ON}
_THIRD = {_MANAGE: "manages", _WORK: "works on", _USE: "uses", _REPORT: "reports to", _DEPEND: "depends on"}
_BASE = {_MANAGE: "manage", _WORK: "work on", _USE: "use", _REPORT: "report to", _DEPEND: "depend on"}

_KIND = {
    **dict.fromkeys(("project", "projects", "pariyojna"), ("projects", EntityType.PROJECT)),
    **dict.fromkeys(("technology", "technologies", "tech", "takneek", "taknik"), ("technologies", EntityType.TECHNOLOGY)),
    **dict.fromkeys(("tool", "tools"), ("tools", EntityType.TECHNOLOGY)),
    **dict.fromkeys(("framework", "frameworks"), ("frameworks", EntityType.TECHNOLOGY)),
    **dict.fromkeys(("database", "databases"), ("databases", EntityType.TECHNOLOGY)),
    **dict.fromkeys(("department", "departments", "vibhag"), ("department", EntityType.DEPARTMENT)),
    **dict.fromkeys(("team", "teams"), ("team", EntityType.DEPARTMENT)),
    **dict.fromkeys(("company", "companies"), ("company", EntityType.COMPANY)),
    **dict.fromkeys(("product", "products"), ("products", EntityType.PRODUCT)),
    **dict.fromkeys(("developer", "developers"), ("developers", EntityType.PERSON)),
    **dict.fromkeys(("engineer", "engineers"), ("engineers", EntityType.PERSON)),
    **dict.fromkeys(("log", "logon", "logo", "people", "employee", "employees", "member", "members"),
                    ("people", EntityType.PERSON)),
}
_PRONOUN = frozenset([
    "uska", "uski", "uske", "iska", "iski", "iske", "unka", "unki", "unke", "woh", "wo", "vo", "yeh", "ye", "usko",
    "isko", "unko", "usne", "unhone", "usme", "usmein", "isme", "ismein", "uspar", "ispar",
])
_THAT = frozenset(["us", "is", "usi", "isi", "wahi"])  # "us project par", "us par"
_RELATIVE = frozenset(["jo", "jis", "jin", "jinhe", "jinko", "jisko", "jinme", "jinmein", "jisme", "jismein"])
_BACK = frozenset([
    "un", "unn", "us", "unhe", "unhen", "unhein", "unko", "usko", "unka", "unki", "unke", "uska", "uski", "uske",
    "unme", "unmein", "usme", "usmein", "unpar", "uspar", "woh", "wo", "vo", "ve",
])  # what a "jo ..." clause is picked up with: "jo projects ..., UN par kaun ..."
_EVERY = frozenset(["sabhi", "saare", "saari", "sab", "koi", "in", "aise"])
_COMMON = frozenset(["common", "shared", "samaan", "saman", "dono"])
_ON = frozenset(["par", "pe", "mein", "me", "main", "mai"])
_AFTER = {"mein": "mein", "me": "mein", "main": "mein", "mai": "mein", "par": "par", "pe": "par", "ka": "ka", "ke": "ka",
          "ki": "ka", "aur": "aur"}
_FILLER = frozenset([
    "hai", "hain", "ho", "hoon", "tha", "thi", "the", "hota", "hoti", "hote", "hua", "hui", "hue", "raha", "rahi",
    "rahe", "karta", "karti", "karte", "karna", "karo", "karein", "karen", "kare", "kar", "kiya", "kiye", "kiyaa",
    "gaya", "gayi", "gaye", "jata", "jati", "jate", "jaata", "jaati", "jaate", "ka", "ki", "ke", "ko", "ne", "se",
    "tak", "liye", "wala", "wali", "wale", "waale", "ya", "bhi", "hi", "to", "toh", "na", "ji", "please", "kripya",
    "zara", "batao", "bataiye", "bataye", "bataen", "batana", "bata", "bataao", "do", "dijiye", "de", "dein",
    "dikhao", "dikhaiye", "samjhao", "samjhaiye", "samjhana", "mujhe", "humein", "hume", "hame", "humko", "hum",
    "main", "aap", "tum", "sab", "sabhi", "saare", "saari", "saara", "kuch", "koi", "un", "in", "unn", "inn",
    "baare", "bare", "beech", "naam", "list", "are", "a", "an", "of", "sa", "si", "aise", "saath", "matlab", "arth",
    "aata", "aati", "aate", "hone", "karne", "dwara", "wajah",
]) | _ON

_TOKEN = re.compile(r"[\u0900-\u0963\u0966-\u097F]+|[A-Za-z0-9][A-Za-z0-9+#.\-/_]*[A-Za-z0-9+#]|[A-Za-z0-9]")
_SMALLTALK = re.compile(
    r"^(?:(?:namaste|namaskar|pranam|salaam|salam|hello|hi|hey|shukriya|dhanyavad|dhanyawad|thanks|thank you|madad|"
    r"madad karo|help karo|kaise ho|kaise ho aap|kaise hain|aap kaise ho|aap kaise hain|kya haal hai|aap kaun ho|"
    r"aap kaun hain|tum kaun ho|(?:aap|tum) kya kar sakte (?:ho|hain)|(?:aap|tum) kya karte (?:ho|hain)|ji|bhai|dost)\s*)+$"
)


@dataclass
class _Word:
    raw: str
    norm: str
    name: bool = False  # belongs to the name of something ("Project" in "Project Alpha")

    @property
    def known(self) -> bool:
        return (self.norm in _QUESTION or self.norm in _RELATION or self.norm in _KIND or self.norm in _FILLER
                or self.norm in _PRONOUN or self.norm in _THAT or self.norm in _RELATIVE or self.norm in _BACK
                or self.norm in _COMMON or self.norm == "aur")

    @property
    def noun(self) -> bool:
        return self.norm in _KIND and not self.name


@dataclass
class _Part:
    """A name or a noun, with the small word that follows it ("mein", "par", "ka", "aur" or "")."""

    text: str
    after: str = ""
    name: bool = True


def _words(question: str) -> list[_Word]:
    words: list[_Word] = []
    for raw in _TOKEN.findall(question):
        norm = _ROMAN.get(raw, raw).casefold()
        previous = words[-1].norm if words else ""
        if norm in {"sa", "si", "se", "saa"} and previous in {"kaun", "kon"}:
            words[-1].norm = "kaunsa"  # "kaun si" = which
        elif previous == "kis" and norm in {"ko", "ne"}:
            words[-1].norm += norm
        elif norm == previous and norm in _QUESTION:
            continue  # "kaun kaun"
        else:
            words.append(_Word(raw, norm))
    for i, word in enumerate(words):
        after = words[i + 1] if i + 1 < len(words) else None
        before = words[i - 1] if i else None
        if word.norm == "project":  # "Project Alpha", but not "kaun se project Kafka use karte hain"
            word.name = (after is not None and not after.known
                         and (before is None or before.norm not in {*_QUESTION, *_THAT, *_RELATIVE, *_BACK, *_EVERY}))
        elif word.norm in {"department", "team"}:  # "Engineering Department"
            word.name = before is not None and not before.known and before.raw[:1].isupper()
        else:
            word.name = not word.known
        if word.name and word.raw in _ROMAN:
            word.raw = word.norm.title()  # "प्रोजेक्ट Alpha" -> "Project Alpha"
    return words


def _focus(focus: list[dict[str, str]], *, person: bool | None = None, kind: str | None = None) -> str | None:
    for entity in focus:
        is_person = entity.get("type") == EntityType.PERSON
        if (kind is None or entity.get("type") == kind) and (person is None or person == is_person):
            return entity["name"]
    return None


def _resolve_pronouns(words: list[_Word], focus: list[dict[str, str]]) -> None:
    """Put the entity a follow-up refers to ("us project par", "woh kisko report karta hai") back into the question."""
    if not focus or any(w.norm in _RELATIVE for w in words):  # "jo projects ..., un par": refers to itself
        return
    relations = {_RELATION[w.norm] for w in words if w.norm in _RELATION}
    subject = any(w.norm in {"woh", "wo", "vo", "usne", "unhone"} for w in words)
    wants_person = _REPORT in relations or (subject and bool(relations & {_MANAGE, _WORK}))
    fallback = _focus(focus, person=wants_person) or _focus(focus)
    for i, word in enumerate(words):
        after = words[i + 1] if i + 1 < len(words) else None
        if word.norm in _PRONOUN:
            name = fallback
        elif word.norm in _THAT and after is not None and after.noun:
            name = _focus(focus, kind=_KIND[after.norm][1])
            if name:
                after.raw = after.norm = "wala"  # the kind is part of the name now
        elif word.norm in _THAT and after is not None and after.norm in _ON:
            name = fallback
        else:
            continue
        if name:
            word.raw, word.norm, word.name = name, name.casefold(), True


def _parts(words: list[_Word], skip: set[int]) -> list[_Part]:
    parts: list[_Part] = []
    joined = False  # the previous word belongs to the same name
    for i, word in enumerate(words):
        if i in skip:
            joined = False
        elif word.name or word.noun:
            starts = word.noun or not joined or (word.norm == "project" and len(parts[-1].text.split()) > 0)
            if starts:
                parts.append(_Part(word.raw if word.name else _KIND[word.norm][0], name=word.name))
            else:
                parts[-1].text += " " + word.raw
            joined = word.name
        else:
            if joined or (parts and not parts[-1].after):
                parts[-1].after = _AFTER.get(word.norm, "")
            joined = False
    return parts


def _phrase(parts: list[_Part]) -> str:
    """"Project Alpha aur Project Beta" -> "Project Alpha and Project Beta"; "Project Beta ka budget" -> "budget of ..."."""
    text = ""
    for i, part in enumerate(parts):
        previous = parts[i - 1] if i else None
        if previous is None:
            text = part.text
        elif previous.after == "aur":
            text += " and " + part.text
        elif previous.after == "ka":
            text = f"{part.text} of {text}"
        else:
            text += " " + part.text
    return text


def _describe(words: list[_Word], verb: int, noun: str) -> str:
    """The noun with what is said about it: "Kafka use karne wale projects" -> "projects that use Kafka"."""
    relation = _RELATION[words[verb].norm]
    who = _phrase(_parts(words[:verb], set()))
    if not who or relation not in _BASE:
        return noun
    passive = not any(w.norm in {"wala", "wale", "wali", "waale", "karne"} for w in words[verb + 1:verb + 3])
    return f"{noun} that {who} {_THIRD[relation]}" if passive else f"{noun} that {_BASE[relation]} {who}"


def _split_clause(words: list[_Word]) -> tuple[list[_Word], str | None]:
    """Take "jo projects Kafka use karte hain" out of the question: (the rest, "projects that use Kafka")."""
    start = next((i for i, w in enumerate(words) if w.norm in _RELATIVE and not w.name), None)
    if start is None:
        return words, None
    back = next((i for i in range(start + 1, len(words)) if words[i].norm in _BACK and not words[i].name), None)
    clause = words[start + 1:back] if back is not None else words[start + 1:]
    main = words[:start] + (words[back + 1:] if back is not None else [])
    at = next((i for i, w in enumerate(clause) if w.noun), None)
    if at is not None:
        noun = _KIND[clause[at].norm][0]
    else:  # "un projects par kaun kaam karta hai jo Kafka use karte hain"
        inside = next((i for i, w in enumerate(main) if w.noun), None)
        if inside is None:
            return [w for w in words if w.norm not in _RELATIVE], None
        noun = _KIND[main.pop(inside).norm][0]
    verb = next((i for i in range(len(clause) - 1, -1, -1) if clause[i].norm in _RELATION and not clause[i].name), None)
    who = _phrase(_parts(clause, {at} if at is not None else set()))
    if verb is None or not who or _RELATION[clause[verb].norm] not in _BASE:
        return main, f"{who} {noun}".strip()
    relation = _RELATION[clause[verb].norm]
    # "jin projects ko Rahul manage karta hai": the noun is the object of the clause
    is_object = at is not None and at + 1 < len(clause) and clause[at + 1].norm in {"ko", *_ON}
    if is_object and relation == _USE:  # "jin projects mein Kafka use hota hai"
        is_object = False
    return main, f"{noun} that {who} {_THIRD[relation]}" if is_object else f"{noun} that {_BASE[relation]} {who}"


def _asked_noun(words: list[_Word], position: int) -> int | None:
    """Index of the noun a "which" / "how many" belongs to: right after it, or before it ("technologies kaun si hain")."""
    after = position + 1
    if after < len(words) and words[after].noun:
        return after
    before = [i for i in range(position) if words[i].noun]
    if before:
        return before[-1]
    return next((i for i in range(after, len(words)) if words[i].noun), None)


def _which(noun: str, kind: str, relation: str | None, rest: str, on_object: bool, plain: bool) -> str:
    if not rest:
        return f"Which {noun} are there?"
    does = "does" if plain and " and " not in rest else "do"
    if relation == _PART or (relation in {None, _WORK} and kind == EntityType.DEPARTMENT):
        return f"Which {noun} {does} {rest} belong to?"
    if relation in {None, _WORK} and kind == EntityType.COMPANY:
        return f"Which company {does} {rest} work for?"
    if relation in {None, _USE} and kind == EntityType.TECHNOLOGY:
        return f"Which {noun} {does} {rest} use?" if plain else f"Which {noun} are used in {rest}?"
    if relation is None or relation == _RELATED:
        return f"Which {noun} are connected to {rest}?"
    sources, targets = RELATION_CONSTRAINTS[_EDGE[relation]]
    is_object = kind in targets and (kind not in sources or on_object)
    return f"Which {noun} {does} {rest} {_BASE[relation]}?" if is_object else f"Which {noun} {_BASE[relation]} {rest}?"


def _who(relation: str | None, whom: bool, rest: str, parts: list[_Part], words: list[_Word]) -> str:
    inside = any(w.norm in _ON for w in words)
    team = next((p for p in parts if not p.name and p.text == "team"), None)
    if team is not None and len(parts) > 1 and relation in {None, _WORK}:  # "Project Alpha ki team mein kaun hai"
        rest = _phrase([p for p in parts if p is not team])
        return f"Who works on {rest}?" if rest.startswith("Project ") else f"Who is in the team of {rest}?"
    if relation == _REPORT:
        return f"Who does {rest} report to?" if whom else f"Who reports to {rest}?"
    if relation in {None, _WORK} and inside and re.search(r"\b(?:Department|Team)$", rest):
        return f"Who belongs to {rest}?"
    if relation == _WORK and any(p.after == "mein" for p in parts) and not rest.startswith("Project "):
        return f"Who works for {rest}?"  # "TechCorp mein kaun kaam karta hai"
    if relation == _MANAGE and any(w.norm in {"manager", "boss"} for w in words) and not re.search(r"^Project |\bthat\b", rest):
        return f"Who is {rest}'s manager?"
    if relation in _THIRD:
        return f"Who {_THIRD[relation]} {rest}?"
    return f"Who works on {rest}?" if inside else f"Who is {rest}?"


def to_english(question: str, focus: list[dict[str, str]] | None = None) -> str:
    """``question`` (Hindi or Hinglish) in simple English; ``focus`` holds the entities of the previous turns."""
    words = _words(question)
    if not words:
        return question
    if _SMALLTALK.match(" ".join(w.norm for w in words)):
        return "hello"
    _resolve_pronouns(words, focus or [])
    words, clause = _split_clause(words)

    asked = next((i for i, w in enumerate(words) if w.norm in _QUESTION and not w.name), None)
    q = _QUESTION[words[asked].norm] if asked is not None else None
    used: set[int] = set() if asked is None else {asked}
    # Hindi puts the verb last, so the last relation word is the main one; an earlier one describes a noun.
    verbs = [i for i, w in enumerate(words) if w.norm in _RELATION and not w.name]
    relation = _RELATION[words[verbs[-1]].norm] if verbs else None
    used.update(verbs[-1:])

    noun = kind = None
    on_object = False
    if q in {_WHICH, _COUNT, None}:
        at = _asked_noun(words, asked if asked is not None else -1) if q or not verbs or clause else None
        if at is not None:
            noun, kind = _KIND[words[at].norm]
            on_object = at + 1 < len(words) and words[at + 1].norm in _ON
            used.add(at)
        elif q == _WHICH:  # "kis par", "kis mein"
            q = _WHAT

    described = None
    if len(verbs) > 1:  # "Rahul ke manage kiye hue Kafka projects par ..."
        target = next((i for i in range(verbs[0] + 1, len(words)) if words[i].noun and i not in used), None)
        if target is not None:
            label = _phrase(_parts(words[verbs[0]:target + 1], {0, *(i - verbs[0] for i in used)}))
            described = _describe(words, verbs[0], label)
            used.update(range(target + 1))
    parts = _parts(words, used)
    rest = " ".join(p for p in (clause or described, _phrase(parts)) if p)
    plain = not clause and not described and all(p.name for p in parts)

    if any(w.norm in _COMMON for w in words) and noun and " and " in rest:
        return f"Which {noun} are shared between {rest}?"
    if relation == _RELATED and noun is None and " and " in rest:
        return f"How are {rest} related?"
    if noun is not None and kind is not None:
        return _which(noun, kind, relation, rest, on_object, plain)
    if not rest:
        return question
    if q in {_WHO, _WHOM}:
        return _who(relation, q == _WHOM, rest, parts, words)

    place = next((p.text for p in parts if p.after == "mein"), None)
    others = _phrase([p for p in parts if p.text != place])
    if q == _WHERE:
        return f"Which company does {rest} work for?" if relation == _WORK else f"Where is {rest} located?"
    if q == _HOW:
        if relation == _USE:
            return f"How is {others} used in {place}?" if place and others else f"How is {rest} used?"
        return f"How does {rest} work?"
    if q == _WHY:
        if relation == _USE:
            return f"Why does {place} use {others}?" if place and others else f"Why is {rest} used?"
        return f"Why does {rest} {_BASE[relation]}?" if relation in _BASE else f"Why {rest}?"
    if q == _WHEN:
        return f"When is {rest}?"
    the = "the " if " of " in rest else ""
    if q == _COUNT:
        return f"What is {the}{rest}?"
    if q == _WHAT:
        yes_no = asked in {0, len(words) - 1} and len(parts) > 1 and relation in _BASE
        if yes_no:  # "Kya Rahul Project Alpha ko manage karta hai?"
            return f"Does {parts[0].text} {_BASE[relation or _USE]} {_phrase(parts[1:])}?"
        if relation == _WORK and words[asked or 0].norm == "kis":  # "Kafka kis kaam aata hai"
            return f"What is {rest}?"
        if relation == _USE:
            return f"Which technologies does {rest} use?" if plain else f"Which technologies are used in {rest}?"
        if relation in _BASE:
            return f"What does {rest} {_BASE[relation]}?"
        doing = any(w.norm in {"karta", "karti", "karte"} for w in words)
        return f"What does {rest} do?" if doing else f"What is {the}{rest}?"
    if relation in _BASE and len(parts) > 1:
        return f"Tell me about {parts[0].text} and {_phrase(parts[1:])}"
    return f"Tell me about {the}{rest}"
