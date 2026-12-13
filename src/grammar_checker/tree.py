"""Small queries over the dependency tree, shared by the rules."""
from __future__ import annotations

from spacy.tokens import Span, Token

from .models import Evidence

SUBJECTS = ("nsubj", "nsubjpass")
CLAUSAL_SUBJECTS = ("csubj", "csubjpass")
FINITE_TAGS = ("VBZ", "VBP", "VBD", "MD")
_SUBORDINATE = {"relcl", "advcl", "acl", "ccomp", "csubj", "csubjpass", "pcomp", "xcomp"}


def children(token: Token, *deps: str) -> list[Token]:
    return [c for c in token.children if c.dep_ in deps]


def child(token: Token, *deps: str) -> Token | None:
    return next((c for c in token.children if c.dep_ in deps), None)


def finite_verb(verb: Token) -> Token | None:
    """The token in `verb`'s group that carries tense: its first auxiliary, or itself."""
    auxes = children(verb, "aux", "auxpass")
    carrier = auxes[0] if auxes else verb
    return carrier if carrier.tag_ in FINITE_TAGS else None


def has_finite_main_clause(sent: Span) -> bool:
    """Is any finite verb reachable from the root without entering a subordinate clause?"""
    for t in sent:
        if t.tag_ not in FINITE_TAGS:
            continue
        node = t
        while node.dep_ not in _SUBORDINATE and node.head.i != node.i:
            node = node.head
        if node.dep_ not in _SUBORDINATE:
            return True
    return False


def arc(token: Token, note: str) -> Evidence:
    head = token.head
    return Evidence(
        "arc", token.text, token.idx, token.idx + len(token), token.dep_, note,
        head.text, head.idx, head.idx + len(head),
    )


def feature(token: Token, relation: str, note: str) -> Evidence:
    return Evidence("feature", token.text, token.idx, token.idx + len(token), relation, note)


def lexical(token: Token, list_name: str, note: str) -> Evidence:
    return Evidence("lexicon", token.text, token.idx, token.idx + len(token), list_name, note)
