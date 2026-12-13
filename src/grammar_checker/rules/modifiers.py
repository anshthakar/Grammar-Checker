"""MOD001-MOD004: dangling and misplaced modifiers.

The parse identifies an opening modifier with no subject, and the main subject
the reader will attach it to. It can't say whether that pairing is absurd, so
the final step looks words up, and the evidence always shows that it did.
"""
from __future__ import annotations

from collections.abc import Iterator

from spacy.tokens import Span, Token

from .. import lexicon as lx
from ..models import Edit, Evidence, Finding
from ..tree import CLAUSAL_SUBJECTS, SUBJECTS, arc, child, children, feature, lexical
from . import RULES


def detect(sent: Span) -> Iterator[Finding]:
    for verb in sent:
        subject = child(verb, *SUBJECTS, "expl")
        if subject is not None:
            for modifier in verb.lefts:
                if modifier.i < subject.i:
                    yield from _participle(modifier, subject)
                    yield from _prepositional(modifier, subject)
                    yield from _infinitive(modifier, verb, subject)
    for token in sent:
        yield from _limiter(token)


def _needs_sentient_doer(verb: Token) -> Evidence | None:
    if verb.lower_ in lx.DETACHED_PARTICIPLES:
        return None
    if verb.lower_ in lx.PSYCH_PARTICIPLES:
        return lexical(verb, "feeling participles", f"only a person or animal can be “{verb.lower_}”")
    lemma = verb.lemma_.lower()
    if verb.tag_ != "VBG" or lemma not in lx.SENTIENT_VERBS:
        return None
    obj = child(verb, "dobj")
    if lemma in lx.OBJECT_SENSITIVE and obj is not None and child(obj, "det", "poss") is None:
        return None  # "Driving growth, the policy ..."
    return lexical(verb, "sentient verbs", f"only a person or animal can “{lemma}”")


def _cannot_act(subject: Token) -> Evidence | None:
    if subject.lower_ in lx.INANIMATE_PRONOUNS:
        return lexical(subject, "inanimate pronouns", f"“{subject.text}” is not a person or animal")
    if subject.pos_ != "NOUN" or subject.ent_type_ in ("PERSON", "ORG", "NORP", "GPE"):
        return None
    if any(lx.noun_animacy(c.lemma_) is not False for c in subject.conjuncts):
        return None
    if lx.noun_animacy(subject.lemma_) is False:
        return lexical(subject, "WordNet animacy", f"“{subject.text}” is a thing, not a person or animal")
    return None


def _phrase(modifier: Token) -> tuple[int, int, str]:
    first, last = modifier.left_edge, modifier.right_edge
    return first.idx, last.idx + len(last), modifier.doc[first.i : last.i + 1].text


def _dangling(rule_id: str, modifier: Token, verb: Token, subject: Token, *shape: Evidence) -> Iterator[Finding]:
    if child(verb, *SUBJECTS, *CLAUSAL_SUBJECTS) is not None:
        return  # the modifier has its own subject
    if verb.sent.text.rstrip().endswith("?"):
        return  # "Looking at the figures, is it true ...?" addresses the reader
    needs, cannot = _needs_sentient_doer(verb), _cannot_act(subject)
    if needs is None or cannot is None:
        return
    start, end, phrase = _phrase(modifier)
    yield Finding(
        rule_id, RULES[rule_id].severity, start, end,
        f"“{phrase}” seems to describe “{subject.text}”, which can't be what you mean. "
        "Say who it describes, either in this phrase or as the subject of the main clause.",
        (*shape, arc(subject, "readers take this subject as the doer"), needs, cannot),
    )


def _participle(modifier: Token, subject: Token) -> Iterator[Finding]:
    feeling = modifier.lower_ in lx.PSYCH_PARTICIPLES
    if modifier.dep_ == "advcl" and (modifier.tag_ == "VBG" or feeling) and not children(modifier, "aux", "auxpass"):
        yield from _dangling("MOD001", modifier, modifier, subject,
                             arc(modifier, "an opening clause with no subject of its own"))


def _prepositional(modifier: Token, subject: Token) -> Iterator[Finding]:
    if modifier.dep_ == "prep" and modifier.lower_ in lx.OPENING_PREPOSITIONS:
        gerund = child(modifier, "pcomp")
        if gerund is not None and gerund.tag_ == "VBG":
            yield from _dangling("MOD002", modifier, gerund, subject,
                                 arc(modifier, "an opening phrase"),
                                 arc(gerund, "its verb has no subject of its own"))


def _infinitive(modifier: Token, verb: Token, subject: Token) -> Iterator[Finding]:
    to = child(modifier, "aux")
    if modifier.dep_ != "advcl" or modifier.tag_ != "VB" or to is None or to.lower_ != "to":
        return
    if child(modifier, *SUBJECTS) is not None or child(verb, "agent") is not None:
        return
    passive, cannot = child(verb, "auxpass"), _cannot_act(subject)
    if modifier.lemma_.lower() in lx.DISCOURSE_INFINITIVES or subject.lower_ == "it":
        return  # "To summarize, ...", "it may be said that ..."
    if passive is None or subject.dep_ != "nsubjpass" or cannot is None:
        return
    start, end, phrase = _phrase(modifier)
    yield Finding(
        "MOD003", RULES["MOD003"].severity, start, end,
        f"“{phrase}” is someone's goal, but the passive main clause names no one, only “{subject.text}”. "
        "Make that person the subject. This is often tolerated in technical writing.",
        (arc(modifier, "an opening purpose clause with no subject"),
         arc(subject, "the main subject receives the action"),
         arc(passive, "the main clause is passive"), cannot),
    )


def _limiter(token: Token) -> Iterator[Finding]:
    verb = token.head
    if token.dep_ != "advmod" or token.lower_ not in lx.LIMITERS or verb.pos_ != "VERB" or token.i > verb.i:
        return
    obj = child(verb, "dobj")
    if obj is None or obj.i < verb.i or child(verb, "neg") is not None:
        return
    number = obj if obj.tag_ == "CD" else child(obj, "nummod")
    if number is None or token.is_sent_start:
        return
    target = obj.left_edge
    if target.i <= verb.i:
        return
    word = token.lower_
    yield Finding(
        "MOD004", RULES["MOD004"].severity, token.idx, token.idx + len(token),
        f"“{token.text}” modifies the verb “{verb.text}” here. If you mean the amount, "
        f"put it there: “{word} {token.doc[target.i : number.i + 1].text}”.",
        (arc(token, "the limiter is attached to the verb"),
         arc(obj, "the verb's object"),
         feature(number, number.tag_, "the number it probably belongs to")),
        (Edit(token.idx, token.nbor(1).idx, ""), Edit(target.idx, target.idx, f"{word} ")),
    )
