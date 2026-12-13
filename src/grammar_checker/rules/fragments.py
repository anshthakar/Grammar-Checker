"""FRG001-FRG004: sentence fragments.

Only text that ends in sentence punctuation is examined: without it, the text
is a heading, a list item, or something still being typed.
"""
from __future__ import annotations

from collections.abc import Iterator

from spacy.tokens import Span, Token

from .. import lexicon as lx
from ..models import Evidence, Finding
from ..tree import SUBJECTS, arc, child, children, feature, finite_verb, has_finite_main_clause
from . import RULES

_QUOTES = "\"'“”‘’"
# Beyond this length, a sentence parsed as a bare noun phrase is nearly always a misparse.
MAX_NOUN_PHRASE_WORDS = 20


def detect(sent: Span) -> Iterator[Finding]:
    words = [t for t in sent if not t.is_punct and not t.is_space]
    text = sent.text.strip()
    if len(words) < 3 or text[0] in _QUOTES or ":" in text:
        return
    if words[0].text[0].islower():
        return  # probably the tail of a sentence that was split in the wrong place
    end = text.rstrip(_QUOTES + ")")[-1:]
    if end not in (".", "!", "…") or _answers_a_question(sent):
        return
    for rule in (_subordinate, _relative, _participle_only, _noun_phrase):
        found = rule(sent, words, end)
        if found is not None:
            yield found
            return


def _answers_a_question(sent: Span) -> bool:
    return sent.doc[: sent.start].text.rstrip().rstrip(_QUOTES).endswith("?")


def _finding(rule_id: str, words: list[Token], message: str, *evidence: Evidence) -> Finding:
    last = words[-1]
    return Finding(rule_id, RULES[rule_id].severity, words[0].idx, last.idx + len(last), message, evidence)


def _root(root: Token, note: str) -> Evidence:
    return feature(root, f"ROOT, {root.tag_}", note)


def _hides_main_clause(sent: Span) -> bool:
    """Is there another full clause that nothing subordinates?

    If so it is the main clause, whatever the parser chose as the root. An
    unmarked object clause ("because he said he was tired") doesn't count.
    """
    for verb in sent:
        subject = child(verb, *SUBJECTS)
        if verb == sent.root or subject is None or finite_verb(verb) is None:
            continue
        if verb.dep_ == "relcl" and not any(c.dep_ == "dobj" and c.i > verb.i for c in verb.children):
            continue  # with an object after it, it can't be "the house [that] he built"
        if child(verb, "mark") is not None or any(c.tag_ in ("WRB", "WDT", "WP") for c in verb.children):
            continue
        object_clause = verb.dep_ == "ccomp" and verb.head.lemma_ in lx.CLAUSE_TAKERS
        if not object_clause or any(t.text == "," for t in sent.doc[sent.start : subject.i]):
            return True
    return False


def _has_stray_verb(root: Token) -> bool:
    """Does the noun phrase hold a verb that may be its real predicate, mis-attached?"""
    for t in root.subtree:
        if t.dep_ == "relcl" and finite_verb(t) is not None:
            if child(t, *SUBJECTS) is None and not any(c.tag_ in ("WDT", "WP") for c in t.subtree):
                return True  # "The delay has caused ..." read as "the delay [that] has caused"
        if t.dep_ == "acl" and t.head == root and t.tag_ == "VBN" and t.lower_.endswith("ed"):
            return True  # "The plan called for ...": past tense or participle?
    return False


def _subordinate(sent: Span, words: list[Token], end: str) -> Finding | None:
    root = sent.root
    opener = next((c for c in children(root, "mark", "advmod") if c.lower_ in lx.SUBORDINATORS), None)
    if opener is None or not (opener == words[0] or opener == words[1] and words[0].pos_ in ("CCONJ", "ADV")):
        return None
    follower = words[words.index(opener) + 1]
    if follower.tag_ == "CD" or (follower.lower_ == "that" and opener.tag_ == "IN"):
        return None  # "Since 1892 ...", "After that ...": a preposition, not a conjunction
    if opener.dep_ == "advmod" and opener.tag_ != "WRB":
        return None  # "Once, he left."
    subjects = children(root, *SUBJECTS)
    if not subjects or finite_verb(root) is None:
        return None
    if any(t.text == "," for t in sent.doc[opener.i : subjects[-1].i]):
        return None  # "Since the war, when ..., this has ...": the opener belongs to an earlier phrase
    if opener.lower_ == "if" and words[1].lower_ == "only":
        return None  # "If only I knew."
    if _hides_main_clause(sent):
        return None
    return _finding(
        "FRG001", words,
        f"“{opener.text}” makes this a dependent clause, but there is no main clause for it to depend on. "
        f"Join it to a neighbouring sentence, or drop “{opener.text}”.",
        arc(opener, "subordinates the verb it attaches to"),
        _root(root, "that verb is the top of the sentence, so no main clause governs it"),
    )


def _relative(sent: Span, words: list[Token], end: str) -> Finding | None:
    root, first = sent.root, words[0]
    if first.lower_ not in ("which", "who") or first.head != root or first.dep_ not in (*SUBJECTS, "dobj"):
        return None
    if len(words) < 4 or finite_verb(root) is None:
        return None
    return _finding(
        "FRG004", words,
        f"“{first.text}” refers back to an earlier sentence, so this can't stand alone. "
        "Join it to that sentence, or end it with a question mark if it is a question.",
        arc(first, "a relative pronoun in the main clause"),
        _root(root, "there is no noun above this clause for the pronoun to refer to"),
    )


def _participle_only(sent: Span, words: list[Token], end: str) -> Finding | None:
    root = sent.root
    if root.tag_ not in ("VBG", "VBN") or children(root, "aux", "auxpass"):
        return None
    if has_finite_main_clause(sent) or _hides_main_clause(sent) or root.lower_ in lx.DETACHED_PARTICIPLES:
        return None
    if root.tag_ == "VBN" and child(root, *SUBJECTS) is not None:
        return None  # more likely a past tense mis-tagged as a participle
    return _finding(
        "FRG002", words,
        f"“{root.text}” needs a helping verb to be a complete verb, and there isn't one. "
        "Add one (such as “is” or “was”), or join this to a neighbouring sentence.",
        _root(root, "the main verb is only a participle"),
        feature(root, "no aux", "no helping verb is attached to it"),
    )


def _noun_phrase(sent: Span, words: list[Token], end: str) -> Finding | None:
    root = sent.root
    if root.tag_ not in ("NN", "NNS") or end == "!" or len(words) > MAX_NOUN_PHRASE_WORDS:
        return None
    if words[0].tag_ not in ("DT", "PRP$"):
        return None  # "Place project on table.": imperatives are often mis-tagged as nouns
    if has_finite_main_clause(sent) or _hides_main_clause(sent) or child(root, *SUBJECTS) is not None:
        return None
    if _has_stray_verb(root):
        return None
    if any(w.lower_ in lx.SOCIAL_FORMULAS for w in words):
        return None
    if words[0].lower_ == "no":
        return None
    if child(root, "advcl") is not None:
        return None  # nouns don't govern these: the real main verb was mis-tagged
    if root.tag_ == "NNS" and any(c.tag_ == "NNS" for c in children(root, "compound")):
        return None  # "The dogs barks." with the verb mis-tagged as a noun
    clause = child(root, "relcl", "acl")
    evidence = [_root(root, "the top of the sentence is a noun, not a verb")]
    if clause is not None:
        evidence.append(arc(clause, f"this verb only describes “{root.text}”"))
    return _finding(
        "FRG003", words,
        f"This names “{root.text}” but has no main verb saying what it is or does. "
        "Add one, or attach the phrase to a neighbouring sentence.",
        *evidence,
    )
