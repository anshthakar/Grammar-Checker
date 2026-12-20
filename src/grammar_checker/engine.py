"""Splits text into blocks, parses them, and runs every enabled rule."""
from __future__ import annotations

import re
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import replace

import spacy
from spacy.language import Language
from spacy.tokens import Doc

from .markup import Projection, project, source_edits
from .models import Evidence, Finding
from .rules import RULES, detectors

DEFAULT_MODEL = "en_core_web_sm"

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
        self._cache = BlockCache()

    def check(self, text: str) -> list[Finding]:
        return check_blocks(text, self.nlp, self._analyse, self._cache)

    def _analyse(self, doc: Doc) -> Iterator[Finding]:
        for sent in doc.sents:
            for detect in detectors():
                yield from (f for f in detect(sent) if f.rule_id not in self.disabled)


class BlockCache:
    """Findings per block of source text, so an edit only re-checks its own paragraph."""

    def __init__(self, size: int = 4096):
        self._items: OrderedDict[str, tuple[Finding, ...]] = OrderedDict()
        self._size = size

    def get(self, block: str) -> tuple[Finding, ...] | None:
        if block in self._items:
            self._items.move_to_end(block)
        return self._items.get(block)

    def put(self, block: str, findings: tuple[Finding, ...]) -> None:
        self._items[block] = findings
        if len(self._items) > self._size:
            self._items.popitem(last=False)


def check_blocks(
    text: str, nlp: Language, analyse: Callable[[Doc], Iterable[Finding]], cache: BlockCache
) -> list[Finding]:
    """Run `analyse` on the prose of each block; return findings in source offsets."""
    blocks = list(split_blocks(text))
    missing = {block: project(block) for _, block in blocks if cache.get(block) is None}
    docs = nlp.pipe(p.prose for p in missing.values())
    for (block, projection), doc in zip(missing.items(), docs):
        cache.put(block, tuple(to_source(projection, f) for f in analyse(doc)))
    findings = [shift(f, offset) for offset, block in blocks for f in cache.get(block) or ()]
    return sorted(findings, key=lambda f: (f.start, f.end, f.rule_id))


def to_source(p: Projection, f: Finding) -> Finding:
    """Move a finding from prose offsets to source offsets, keeping formatting out of its edits."""
    start, end = p.to_source(f.start, f.end)

    def evidence(e: Evidence) -> Evidence:
        s, t = p.to_source(e.start, e.end)
        if e.head_start is None:
            return replace(e, start=s, end=t)
        hs, ht = p.to_source(e.head_start, e.head_end)
        return replace(e, start=s, end=t, head_start=hs, head_end=ht)

    edits = tuple(x for e in f.edits for x in source_edits(p, e))
    return replace(f, start=start, end=end, evidence=tuple(map(evidence, f.evidence)), edits=edits)


def shift(f: Finding, by: int) -> Finding:
    """Move a finding's offsets from its block to the whole text."""
    if not by:
        return f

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
