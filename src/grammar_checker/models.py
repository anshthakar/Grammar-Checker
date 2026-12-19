"""Data types shared by every rule.

All offsets are Python string indices (code points) into the original text.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import asdict, dataclass
from enum import StrEnum


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    SUGGESTION = "suggestion"


@dataclass(frozen=True)
class Evidence:
    """One fact that made a rule fire.

    kind "arc":     a dependency relation, `text` -relation-> `head`
    kind "feature": something read off a single token (its tag, its position)
    kind "lexicon": a word-list lookup; `relation` names the list
    kind "score":   a number from the local language model; `relation` holds it
    """

    kind: str
    text: str
    start: int
    end: int
    relation: str
    note: str
    head: str | None = None
    head_start: int | None = None
    head_end: int | None = None

    def __str__(self) -> str:
        if self.kind == "arc":
            left = f"{self.text} ─{self.relation}→ {self.head}"
        else:
            left = f"{self.text} [{self.relation}]"
        return f"{left:<34} {self.note}"


@dataclass(frozen=True)
class Edit:
    """Replace text[start:end] with `replacement`."""

    start: int
    end: int
    replacement: str


@dataclass(frozen=True)
class Finding:
    rule_id: str
    severity: Severity
    start: int
    end: int
    message: str
    evidence: tuple[Evidence, ...]
    edits: tuple[Edit, ...] = ()

    def __post_init__(self) -> None:
        # Traceability is an invariant, not a convention.
        if not self.evidence:
            raise ValueError(f"{self.rule_id} produced a finding without evidence")

    def to_dict(self) -> dict:
        return asdict(self)


def apply_edits(text: str, edits: Iterable[Edit]) -> str:
    """Apply one finding's edits, which never overlap, from right to left."""
    for e in sorted(edits, key=lambda e: e.start, reverse=True):
        text = text[: e.start] + e.replacement + text[e.end :]
    return text
