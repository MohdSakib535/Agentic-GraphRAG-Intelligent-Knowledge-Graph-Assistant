"""Hindi and Hinglish: which language a question is in, and what a rule-based system understands of it."""

import pytest

from app.agents.phrases import (
    direct_answer,
    fact_sentence,
    insufficient_answer,
    is_direct,
    is_insufficient,
)
from app.agents.state import INSUFFICIENT_EVIDENCE_ANSWER
from app.retrieval.hinglish import to_english
from app.utils.language import LANGUAGES, answer_language, detect_language, split_language_request

FOCUS = [{"name": "Project Alpha", "type": "Project"}, {"name": "Rahul", "type": "Person"}]


@pytest.mark.parametrize(("text", "language"), [
    ("Who manages Project Alpha?", "en"),
    ("What is Kafka?", "en"),
    ("is it the main project", "en"),
    ("What does KYA mean?", "en"),
    ("Tell me about the Hindi team", "en"),
    ("Project Alpha ko kaun manage karta hai?", "hinglish"),
    ("Kafka kya hai", "hinglish"),
    ("which projects mein Kafka use hota hai", "hinglish"),
    ("Project Alpha को कौन मैनेज करता है?", "hi"),
    ("राहुल कौन है?", "hi"),
    ("Kafka?", None),
    ("Rahul", None),
    ("", None),
])
def test_detect_language(text, language):
    assert detect_language(text) == language


@pytest.mark.parametrize(("text", "question", "language"), [
    ("Who manages Project Alpha? Answer in Hindi", "Who manages Project Alpha?", "hi"),
    ("Who manages Project Alpha, in hinglish please", "Who manages Project Alpha", "hinglish"),
    ("Explain Kafka in Hindi", "Explain Kafka", "hi"),
    ("In Hindi: who manages Alpha?", "who manages Alpha?", "hi"),
    ("Project Alpha ko kaun manage karta hai? Hindi mein batao", "Project Alpha ko kaun manage karta hai?", "hi"),
    ("राहुल कौन है? English mein batao", "राहुल कौन है?", "en"),
    ("Who manages Project Alpha? In Hindi please", "Who manages Project Alpha?", "hi"),
    # Nothing but the wish: the previous question is meant.
    ("Hindi mein batao", "", "hi"),
    ("ab isko hinglish mein samjhao please", "", "hinglish"),
    ("हिंदी में बताओ", "", "hi"),
    ("in English please", "", "en"),
    ("Can you say that in English?", "", "en"),
    # Questions *about* a language are left alone.
    ("Which documents are in English?", "Which documents are in English?", None),
    ("Is the manual in English?", "Is the manual in English?", None),
    ("Hindi", "Hindi", None),
    ("Who works on Project Alpha?", "Who works on Project Alpha?", None),
])
def test_split_language_request(text, question, language):
    assert split_language_request(text) == (question, language)


def test_answer_language_order():
    # 1. what the message asks for, 2. the setting, 3. the language of the question, 4. the previous answer
    assert answer_language("en", "Kafka kya hai? Hindi mein batao", "hinglish") == "hi"
    assert answer_language("en", "Kafka kya hai?", "hi") == "en"
    assert answer_language("auto", "Kafka kya hai?", "en") == "hinglish"
    assert answer_language("auto", "Kafka?", "hi") == "hi"
    assert answer_language("auto", "Kafka?") == "en"
    assert answer_language("auto", "Kafka?", "klingon") == "en"


@pytest.mark.parametrize(("question", "english"), [
    # who
    ("Project Alpha ko kaun manage karta hai?", "Who manages Project Alpha?"),
    ("Project Alpha ka manager kaun hai?", "Who manages Project Alpha?"),
    ("Rahul ka manager kaun hai?", "Who is Rahul's manager?"),
    ("Project Alpha par kaun kaun kaam karta hai?", "Who works on Project Alpha?"),
    ("Project Alpha pe kaun kaam kar raha hai", "Who works on Project Alpha?"),
    ("Project Alpha mein kaun kaam karta hai?", "Who works on Project Alpha?"),
    ("Project Alpha ki team mein kaun kaun hai?", "Who works on Project Alpha?"),
    ("TechCorp mein kaun kaam karta hai?", "Who works for TechCorp?"),
    ("Engineering Department mein kaun hai?", "Who belongs to Engineering Department?"),
    ("Amit kisko report karte hain?", "Who does Amit report to?"),
    ("Rahul ko kaun report karta hai?", "Who reports to Rahul?"),
    ("Rahul kaun hai?", "Who is Rahul?"),
    # which
    ("Kaun se projects Kafka use karte hain?", "Which projects use Kafka?"),
    ("Kafka kaun kaun se projects mein use hota hai?", "Which projects use Kafka?"),
    ("Kafka use karne wale projects kaun se hain?", "Which projects use Kafka?"),
    ("Project Alpha mein kaun si technologies use hoti hain?", "Which technologies does Project Alpha use?"),
    ("Project Alpha mein use hone wali technologies kaun si hain?", "Which technologies does Project Alpha use?"),
    ("Project Alpha mein kya use hota hai?", "Which technologies does Project Alpha use?"),
    ("Amit kin projects par kaam karte hain?", "Which projects does Amit work on?"),
    ("Amit kis project par kaam karta hai?", "Which projects does Amit work on?"),
    ("Rahul kaun se projects manage karta hai?", "Which projects does Rahul manage?"),
    ("Amit kis department mein hai?", "Which department does Amit belong to?"),
    ("Priya kis company mein kaam karti hai?", "Which company does Priya work for?"),
    ("Priya kahan kaam karti hai?", "Which company does Priya work for?"),
    ("Project Alpha par kitne log kaam karte hain?", "Which people work on Project Alpha?"),
    ("Project Alpha aur Project Beta mein common technologies kaun si hain?",
     "Which technologies are shared between Project Alpha and Project Beta?"),
    # what, where, how, why
    ("Project Beta kis par depend karta hai?", "What does Project Beta depend on?"),
    ("Kafka kya hai?", "What is Kafka?"),
    ("Kafka kya hota hai", "What is Kafka?"),
    ("Kafka ka matlab kya hai?", "What is Kafka?"),
    ("Kafka ke baare mein batao", "Tell me about Kafka"),
    ("Project Beta ka budget kitna hai?", "What is the budget of Project Beta?"),
    ("TechCorp kahan hai?", "Where is TechCorp located?"),
    ("Redis kaise kaam karta hai?", "How does Redis work?"),
    ("Project Alpha mein Redis kaise use hota hai?", "How is Redis used in Project Alpha?"),
    ("Project Alpha mein Kafka kyun use hota hai?", "Why does Project Alpha use Kafka?"),
    ("Kya Rahul Project Alpha ko manage karta hai?", "Does Rahul manage Project Alpha?"),
    # two names
    ("Project Alpha aur Project Gamma kaise jude hain?", "How are Project Alpha and Project Gamma related?"),
    ("Rahul aur Kafka ka kya relation hai?", "How are Rahul and Kafka related?"),
    # two steps
    ("Jo projects Kafka use karte hain, un par kaun kaam karta hai?", "Who works on projects that use Kafka?"),
    ("Un projects par kaun kaam karta hai jo Kafka use karte hain?", "Who works on projects that use Kafka?"),
    ("Kafka use karne wale projects par kaun kaam karta hai?", "Who works on projects that use Kafka?"),
    ("Kafka wale projects par kaun kaam karta hai?", "Who works on Kafka projects?"),
    ("Jin projects ko Rahul manage karta hai, un par kaun kaam karta hai?", "Who works on projects that Rahul manages?"),
    ("Jin projects par Amit kaam karta hai unmein kaun si technologies use hoti hain?",
     "Which technologies are used in projects that Amit works on?"),
    ("Rahul ke manage kiye hue Kafka projects par kaun se developers kaam karte hain?",
     "Which developers work on Kafka projects that Rahul manages?"),
    # Devanagari
    ("प्रोजेक्ट Alpha को कौन मैनेज करता है?", "Who manages Project Alpha?"),
    ("कौन से प्रोजेक्ट Kafka इस्तेमाल करते हैं?", "Which projects use Kafka?"),
    ("Project Alpha पर कौन-कौन काम करता है?", "Who works on Project Alpha?"),
    ("Kafka क्या है?", "What is Kafka?"),
    ("Amit किसको रिपोर्ट करते हैं?", "Who does Amit report to?"),
    ("Amit किस को रिपोर्ट करते हैं?", "Who does Amit report to?"),
    ("जो प्रोजेक्ट Kafka इस्तेमाल करते हैं, उन पर कौन काम करता है?", "Who works on projects that use Kafka?"),
    ("Project Alpha में कौन सी टेक्नोलॉजी इस्तेमाल होती हैं?", "Which technologies does Project Alpha use?"),
    # greetings
    ("नमस्ते", "hello"),
    ("namaste, aap kaun ho?", "hello"),
    ("shukriya", "hello"),
    ("aap kya kar sakte hain", "hello"),
])
def test_to_english(question, english):
    assert to_english(question) == english


@pytest.mark.parametrize(("question", "english"), [
    ("us project par kaun kaam karta hai?", "Who works on Project Alpha?"),
    ("us par kaun kaam karta hai?", "Who works on Project Alpha?"),
    ("woh kisko report karta hai?", "Who does Rahul report to?"),
    ("uski technologies kaun si hain?", "Which technologies does Project Alpha use?"),
    ("uska manager kaun hai?", "Who manages Project Alpha?"),
    ("इसका मैनेजर कौन है?", "Who manages Project Alpha?"),
    ("Project Beta ko kaun manage karta hai?", "Who manages Project Beta?"),
])
def test_follow_ups_refer_to_the_previous_turns(question, english):
    assert to_english(question, FOCUS) == english


def test_fixed_answers_are_recognised_in_every_language():
    for language in LANGUAGES:
        assert is_insufficient(insufficient_answer(language)) and not is_insufficient(direct_answer(language))
        assert is_direct(direct_answer(language)) and not is_direct(insufficient_answer(language))
    assert insufficient_answer("en") == insufficient_answer("klingon") == INSUFFICIENT_EVIDENCE_ANSWER
    assert not is_insufficient("Rahul manages Project Alpha. [1]")


def test_fact_sentences():
    fact = {"source": "Rahul", "source_type": "Person", "relationship": "MANAGES", "target": "Project Alpha"}
    assert fact_sentence(fact) == "Rahul manages Project Alpha"
    assert fact_sentence(fact, "hinglish") == "Rahul, Project Alpha ko manage karte hain"
    assert fact_sentence(fact, "hi") == "Rahul, Project Alpha को मैनेज करते हैं"
    uses = {"source": "Project Alpha", "source_type": "Project", "relationship": "USES", "target": "Kafka"}
    assert fact_sentence(uses, "hinglish") == "Project Alpha mein Kafka ka use hota hai"
    assert fact_sentence({**uses, "source": "Amit", "source_type": "Person"}, "hinglish") == "Amit, Kafka ka use karte hain"
    assert fact_sentence({**uses, "relationship": "SPONSORED_BY"}, "hi") == "Project Alpha sponsored by Kafka"
