"""Splits text into blocks, parses them, and runs every enabled rule."""
from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import replace

import spacy
from spacy.language import Language

from .models import Finding
from .rules import RULES, detectors

DEFAULT_MODEL = "en_core_web_lg"

_MARKER = re.compile(r"[ \t]*(?:(?:#{1,6}|[-*+•]|\d+[.)])[ \t]+|>[ \t]*)+")
_TERMINAL = re.compile(r"[.!?…:;,][\"'”’)\]]*$")


def split_blocks(text: str) -> Iterator[tuple[int, str]]:
    """Yield (offset, block) so that headings and list items never share a parse.

    Line breaks inside a wrapped paragraph become spaces, one for one, so
    offset + token.idx is always an index into the original text.
    """
    start: int | None = None
    end = 0
    previous = ""
    fenced = False
    pos = 0

    def flush() -> Iterator[tuple[int, str]]:
        if start is not None and end > start:
            yield start, re.sub(r"[\r\n]", " ", text[start:end])

    for line in text.splitlines(keepends=True):
        body = line.rstrip()
        if body.lstrip().startswith("```"):
            yield from flush()
            start, fenced = None, not fenced
        elif fenced or not body:
            yield from flush()
            start = None
        else:
            marker = _MARKER.match(line)
            # An unpunctuated short line before a capital is a title, not a wrapped line.
            title_break = (
                len(previous) < 60
                and not _TERMINAL.search(previous)
                and body.lstrip()[0].isupper()
            )
            if start is None or marker or title_break or previous.lstrip().startswith("#"):
                yield from flush()
                start = pos + (marker.end() if marker else len(line) - len(line.lstrip()))
            end = pos + len(body)
            previous = body
        pos += len(line)
    yield from flush()


class Checker:
    def __init__(self, model: str | Language = DEFAULT_MODEL, disabled: Iterable[str] = ()):
        self.disabled = frozenset(disabled)
        if unknown := self.disabled - RULES.keys():
            raise ValueError(f"Unknown rule id(s): {', '.join(sorted(unknown))}")
        self.nlp = spacy.load(model) if isinstance(model, str) else model

    def check(self, text: str) -> list[Finding]:
        findings: list[Finding] = []
        blocks = ((block, offset) for offset, block in split_blocks(text))
        for doc, offset in self.nlp.pipe(blocks, as_tuples=True):
            for sent in doc.sents:
                for detect in detectors():
                    findings.extend(
                        _shift(f, offset) for f in detect(sent) if f.rule_id not in self.disabled
                    )
        return sorted(findings, key=lambda f: (f.start, f.end, f.rule_id))


def _shift(f: Finding, by: int) -> Finding:
    """Move a finding's offsets from its block to the whole text."""
    def move(i: int | None) -> int | None:
        return None if i is None else i + by

    return replace(
        f,
        start=f.start + by,
        end=f.end + by,
        evidence=tuple(
            replace(e, start=e.start + by, end=e.end + by,
                    head_start=move(e.head_start), head_end=move(e.head_end))
            for e in f.evidence
        ),
        edits=tuple(replace(e, start=e.start + by, end=e.end + by) for e in f.edits),
    )
