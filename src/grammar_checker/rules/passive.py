"""PAS001-PAS002: passive voice. A style note, never an error."""
from __future__ import annotations

from collections.abc import Iterator

from spacy.tokens import Span, Token

from .. import lexicon as lx
from ..models import Finding
from ..tree import arc, child
from . import RULES


def detect(sent: Span) -> Iterator[Finding]:
    for verb in sent:
        subject, aux = child(verb, "nsubjpass"), child(verb, "auxpass")
        if subject is None or aux is None:
            continue
        doer = _doer(verb)
        if doer is None and verb.lower_ in lx.STATIVE_PARTICIPLES:
            continue  # "The store is closed" is a state, though spaCy labels it auxpass
        shape = (
            arc(subject, "the subject receives the action"),
            arc(aux, f"“{aux.text}” + participle forms the passive"),
        )
        start, end = min(aux.idx, verb.idx), max(aux.idx + len(aux), verb.idx + len(verb))
        if doer is None:
            yield Finding(
                "PAS002", RULES["PAS002"].severity, start, end,
                "Passive voice that doesn't say who did it. That's fine if the doer is unknown or "
                "beside the point; otherwise, name them.",
                shape,
            )
        else:
            name = verb.doc[doer.left_edge.i : doer.right_edge.i + 1].text
            yield Finding(
                "PAS001", RULES["PAS001"].severity, start, end,
                f"Passive voice. For a more direct sentence, make the doer, “{name}”, the subject.",
                (*shape, arc(doer.head, "introduces the doer"), arc(doer, "the doer")),
            )


def _doer(verb: Token) -> Token | None:
    agent = child(verb, "agent")
    doer = child(agent, "pobj") if agent is not None else None
    if doer is None or doer.lemma_.lower() in lx.NON_AGENT_BY or doer.ent_type_ in ("DATE", "TIME"):
        return None
    return doer
