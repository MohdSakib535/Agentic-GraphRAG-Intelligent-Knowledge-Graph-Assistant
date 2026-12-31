"""Questions that the user's own documents can answer, offered at the start of a chat.

Nothing here is invented: each question is built from a fact or a definition that is in the part of the graph the caller
may see, so choosing one leads to an answer. No AI model is needed.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from app.core.access import AccessScope
from app.core.container import Container
from app.db.redis import query_hash
from app.graph.schema import EntityType, RelationType
from app.utils.language import Language

PER_KIND = 5
_VERSION = "suggestions-v1"
# Names come from documents. Only plain ones are put into a question: no line breaks, markup or half sentences.
_CLEAN_NAME = re.compile(r"[^\W_][\w .,&+#/'’()\-]{0,59}")

# kind -> (relationship, side of the asked-about entity, its type, type of the answer)
_FACT_KINDS: dict[str, tuple[RelationType, str, EntityType, EntityType]] = {
    "manager": (RelationType.MANAGES, "target", EntityType.PROJECT, EntityType.PERSON),
    "stack": (RelationType.USES, "source", EntityType.PROJECT, EntityType.TECHNOLOGY),
    "team": (RelationType.WORKS_ON, "target", EntityType.PROJECT, EntityType.PERSON),
    "used_by": (RelationType.USES, "target", EntityType.TECHNOLOGY, EntityType.PROJECT),
    "projects_of": (RelationType.WORKS_ON, "source", EntityType.PERSON, EntityType.PROJECT),
    "reports_to": (RelationType.REPORTS_TO, "source", EntityType.PERSON, EntityType.PERSON),
    "department_of": (RelationType.BELONGS_TO, "source", EntityType.PERSON, EntityType.DEPARTMENT),
    "employer": (RelationType.WORKS_FOR, "source", EntityType.PERSON, EntityType.COMPANY),
    "depends_on": (RelationType.DEPENDS_ON, "source", EntityType.PROJECT, EntityType.PROJECT),
}
# The order in which kinds are offered: four different ones make a varied first impression.
_ORDER = ("manager", "two_steps", "stack", "define", "team", "used_by", "projects_of", "reports_to", "department_of",
          "employer", "depends_on")
_DEFINED_TYPES = (EntityType.TECHNOLOGY, EntityType.PROJECT, EntityType.PRODUCT, EntityType.CONCEPT, EntityType.COMPANY)

QUESTIONS: dict[Language, dict[str, str]] = {
    "en": {
        "manager": "Who manages {n}?",
        "two_steps": "Which people work on projects that use {n}?",
        "stack": "Which technologies does {n} use?",
        "define": "What is {n}?",
        "team": "Who works on {n}?",
        "used_by": "Which projects use {n}?",
        "projects_of": "Which projects does {n} work on?",
        "reports_to": "Who does {n} report to?",
        "department_of": "Which department does {n} belong to?",
        "employer": "Which company does {n} work for?",
        "depends_on": "What does {n} depend on?",
    },
    "hinglish": {
        "manager": "{n} ko kaun manage karta hai?",
        "two_steps": "Jo projects {n} use karte hain, un par kaun kaam karta hai?",
        "stack": "{n} mein kaun si technologies use hoti hain?",
        "define": "{n} kya hai?",
        "team": "{n} par kaun kaun kaam karta hai?",
        "used_by": "Kaun se projects {n} use karte hain?",
        "projects_of": "{n} kin projects par kaam karte hain?",
        "reports_to": "{n} kisko report karte hain?",
        "department_of": "{n} kis department mein hain?",
        "employer": "{n} kis company mein kaam karte hain?",
        "depends_on": "{n} kis par depend karta hai?",
    },
    "hi": {
        "manager": "{n} को कौन मैनेज करता है?",
        "two_steps": "जो प्रोजेक्ट {n} इस्तेमाल करते हैं, उन पर कौन काम करता है?",
        "stack": "{n} में कौन सी टेक्नोलॉजी इस्तेमाल होती हैं?",
        "define": "{n} क्या है?",
        "team": "{n} पर कौन-कौन काम करता है?",
        "used_by": "कौन से प्रोजेक्ट {n} इस्तेमाल करते हैं?",
        "projects_of": "{n} किन प्रोजेक्ट पर काम करते हैं?",
        "reports_to": "{n} किसको रिपोर्ट करते हैं?",
        "department_of": "{n} किस डिपार्टमेंट में हैं?",
        "employer": "{n} किस कंपनी में काम करते हैं?",
        "depends_on": "{n} किस पर निर्भर है?",
    },
}


def choose(names: dict[str, list[str]], limit: int) -> list[tuple[str, str]]:
    """Up to ``limit`` (kind, name) pairs: different kinds first, and about different things where there is a choice."""
    chosen: list[tuple[str, str]] = []
    used: set[str] = set()

    def rounds() -> Iterator[str]:
        for _ in range(PER_KIND):
            yield from _ORDER

    for kind in rounds():
        if len(chosen) >= limit:
            break
        free = [n for n in names.get(kind, []) if (kind, n) not in chosen]
        if free:
            name = next((n for n in free if n not in used), free[0])
            used.add(name)
            chosen.append((kind, name))
    return chosen


class SuggestionService:
    def __init__(self, container: Container) -> None:
        self.reader = container.reader
        self.cache = container.cache

    async def questions(self, tenant_id: str, scope: AccessScope, language: Language, limit: int) -> list[str]:
        """The caller has to make ``scope`` the ambient one (``use_scope``); here it only keeps cached lists apart."""
        digest = query_hash(_VERSION, scope.fingerprint)
        names = await self.cache.get(tenant_id, "suggestions", digest) if self.cache else None
        if names is None:
            names = await self._names(tenant_id)
            if self.cache:
                await self.cache.set(tenant_id, "suggestions", digest, names)
        return [QUESTIONS[language][kind].format(n=name) for kind, name in choose(names, limit)]

    async def _names(self, tenant_id: str) -> dict[str, list[str]]:
        found: dict[str, list[str]] = {}

        def add(kind: str, rows: list[dict[str, Any]]) -> None:
            clean = [r["name"] for r in rows if _CLEAN_NAME.fullmatch(r["name"] or "")]
            if clean:
                found[kind] = clean[:PER_KIND]

        relations = sorted({relation.value for relation, *_ in _FACT_KINDS.values()})
        topics = {(r["relationship"], r["side"], r["type"], r["other_type"]): r["names"]
                  for r in await self.reader.question_topics(tenant_id, relations, PER_KIND)}
        for kind, key in _FACT_KINDS.items():
            add(kind, topics.get(tuple(str(part) for part in key), []))
        add("two_steps", await self.reader.two_step_topics(tenant_id, PER_KIND))
        add("define", await self.reader.defined_entities(tenant_id, [t.value for t in _DEFINED_TYPES], PER_KIND))
        return found
