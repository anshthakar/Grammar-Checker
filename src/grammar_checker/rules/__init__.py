"""Rule catalogue. Each detector is a function: sentence -> findings."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass

from spacy.tokens import Span

from ..models import Finding, Severity

Detector = Callable[[Span], Iterator[Finding]]


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    severity: Severity
    pattern: str  # the dependency pattern, in words


RULES: dict[str, Rule] = {
    r.id: r
    for r in (
        Rule("SVA001", "Subject-verb agreement", Severity.ERROR,
             "nsubj/nsubjpass -> finite verb (or its first aux), and their numbers disagree"),
        Rule("SVA002", "Agreement with a compound subject", Severity.ERROR,
             "subject + cc + conj: 'and' is plural, 'or/nor' follows the nearest noun"),
        Rule("SVA003", "Agreement after 'there'", Severity.ERROR,
             "expl + attr on the same verb: the verb agrees with attr"),
        Rule("SVA004", "Agreement with an indefinite pronoun", Severity.ERROR,
             "nsubj is each/everyone/neither/...: always singular"),
        Rule("SVA005", "Agreement inside a relative clause", Severity.ERROR,
             "who/that/which is nsubj of a relcl: the verb agrees with the noun above the relcl"),
        Rule("MOD001", "Dangling participle", Severity.WARNING,
             "opening advcl (VBG/VBN) with no subject; the main nsubj can't be its doer"),
        Rule("MOD002", "Dangling modifier after a preposition", Severity.WARNING,
             "opening prep -> pcomp (VBG); the main nsubj can't be its doer"),
        Rule("MOD003", "Dangling infinitive", Severity.WARNING,
             "opening 'to' + advcl; the main clause is passive and its subject can't act"),
        Rule("MOD004", "Misplaced limiter", Severity.SUGGESTION,
             "only/almost/nearly/merely is advmod of a verb whose dobj contains a number"),
        Rule("PAS001", "Passive voice with a named doer", Severity.SUGGESTION,
             "nsubjpass + auxpass + agent -> pobj"),
        Rule("PAS002", "Passive voice without a doer", Severity.SUGGESTION,
             "nsubjpass + auxpass, no agent"),
        Rule("FRG001", "Stranded subordinate clause", Severity.WARNING,
             "the ROOT verb itself carries a subordinating mark"),
        Rule("FRG002", "No finite verb", Severity.WARNING,
             "ROOT is VBG/VBN with no aux"),
        Rule("FRG003", "Noun phrase standing alone", Severity.WARNING,
             "ROOT is a noun and there is no main-clause verb"),
        Rule("FRG004", "Stranded relative clause", Severity.WARNING,
             "which/who opens the ROOT clause, and it is not a question"),
    )
}


def detectors() -> tuple[Detector, ...]:
    from . import agreement, fragments, modifiers, passive

    return (agreement.detect, modifiers.detect, passive.detect, fragments.detect)
