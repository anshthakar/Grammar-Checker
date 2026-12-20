"""Inline Markdown: check the prose, keep the formatting.

`project` hides formatting characters (`**`, `*`, `_`, `~~`, backticks,
link syntax, backslash escapes) so the parser sees "The list are" rather than
"The **list** are". It keeps, for every prose character, the index of the
source character it came from.

`source_edits` turns an edit expressed on the prose into edits on the source
that never touch a formatting character, with one exception: when an edit
empties a formatted span completely, its markers are removed too, so deleting
"*very*" doesn't leave "**" behind.

Line-level Markdown (headings, list markers, quotes, code fences) is handled
earlier, by `engine.split_blocks`.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .models import Edit

ESCAPABLE = set("\\`*_{}[]()#+-.!~>|")
_LINK = re.compile(r"!?\[([^\]\n]*)\]\(([^()\s]*)(?:\s+\"[^\"\n]*\")?\)")


@dataclass(frozen=True)
class Pair:
    """A formatted span: its opening and closing markers, in the source."""

    open_start: int
    open_end: int
    close_start: int
    close_end: int


@dataclass(frozen=True)
class Projection:
    source: str
    prose: str
    # positions[i] is the source index of prose[i].
    positions: tuple[int, ...]
    pairs: tuple[Pair, ...]

    def to_source(self, start: int, end: int) -> tuple[int, int]:
        """Source range covering prose[start:end]. An empty range maps to a point."""
        if start < end:
            return self.positions[start], self.positions[end - 1] + 1
        return (self._insertion_point(start),) * 2

    def _insertion_point(self, prose_index: int) -> int:
        """Where to insert before prose[prose_index]: just after the previous character.

        Inserting "only " before "*three*" gives "only *three*", not "*only three*".
        """
        if prose_index > 0:
            return self.positions[prose_index - 1] + 1
        return self.positions[0] if self.positions else len(self.source)


def _hidden_ranges(source: str) -> tuple[list[tuple[int, int]], list[Pair]]:
    hidden: list[tuple[int, int]] = []
    pairs: list[Pair] = []
    openers: list[tuple[str, int, int]] = []  # (marker, start, end)
    i, n = 0, len(source)
    while i < n:
        c = source[i]
        if c == "\\" and i + 1 < n and source[i + 1] in ESCAPABLE:
            hidden.append((i, i + 1))
            i += 2
            continue
        if c == "`":
            run = re.match(r"`+", source[i:]).group()
            close = source.find(run, i + len(run))
            if close != -1:
                hidden += [(i, i + len(run)), (close, close + len(run))]
                pairs.append(Pair(i, i + len(run), close, close + len(run)))
                i = close + len(run)
            else:
                i += len(run)
            continue
        if c in "[!":
            link = _LINK.match(source, i)
            if link and (c == "[" or source[i + 1 : i + 2] == "["):
                text_start, text_end = link.span(1)
                hidden += [(i, text_start), (text_end, link.end())]
                pairs.append(Pair(i, text_start, text_end, link.end()))
                i = link.end()
                continue
        if c in "*_~":
            run = re.match(re.escape(c) + "+", source[i:]).group()
            end = i + len(run)
            before = source[i - 1] if i else " "
            after = source[end] if end < n else " "
            opens, closes = not after.isspace(), not before.isspace()
            if c == "_" and before.isalnum() and after.isalnum():
                opens = closes = False  # snake_case
            if c == "~" and len(run) != 2:
                opens = closes = False
            match = next((k for k in range(len(openers) - 1, -1, -1) if openers[k][0] == run), None)
            if closes and match is not None:
                marker, start, open_end = openers[match]
                del openers[match:]
                hidden += [(start, open_end), (i, end)]
                pairs.append(Pair(start, open_end, i, end))
            elif opens:
                openers.append((run, i, end))
            i = end
            continue
        i += 1
    return hidden, pairs


def project(source: str) -> Projection:
    hidden, pairs = _hidden_ranges(source)
    mask = [False] * len(source)
    for start, end in hidden:
        for k in range(start, end):
            mask[k] = True
    positions = tuple(k for k in range(len(source)) if not mask[k])
    prose = "".join(source[k] for k in positions)
    return Projection(source, prose, positions, tuple(pairs))


def _runs(indices: list[int]) -> list[tuple[int, int]]:
    """Group sorted source indices into contiguous [start, end) runs."""
    runs: list[tuple[int, int]] = []
    for k in indices:
        if runs and runs[-1][1] == k:
            runs[-1] = (runs[-1][0], k + 1)
        else:
            runs.append((k, k + 1))
    return runs


def source_edits(p: Projection, edit: Edit) -> list[Edit]:
    """Express a prose edit as source edits that leave formatting intact."""
    old, new = p.prose[edit.start : edit.end], edit.replacement
    span = p.positions[edit.start : edit.end]
    if not span or span[-1] - span[0] == len(span) - 1:
        # No formatting inside: the edit carries over unchanged.
        start, end = p.to_source(edit.start, edit.end)
        return [Edit(start, end, new)] if (start, end, new) != (start, start, "") else []
    # Formatting inside: touch only the words that change, so "in *order* to" -> "to"
    # deletes "in *order* " and never rewrites the final "to".
    prefix = _common_words(old, new)
    suffix = _common_words(old[prefix:][::-1], new[prefix:][::-1])
    start, end = edit.start + prefix, edit.end - suffix
    inserted = new[prefix : len(new) - suffix]
    if start == end:
        point = p.to_source(start, start)[0]
        return [Edit(point, point, inserted)] if inserted else []

    runs = _runs(list(p.positions[start:end]))
    edits = [Edit(runs[0][0], runs[0][1], inserted)] + [Edit(a, b, "") for a, b in runs[1:]]
    # Remove the markers of any span whose content is now entirely gone.
    deleted = {k for a, b in runs for k in range(a, b)}
    shown = set(p.positions)
    for pair in p.pairs:
        visible = [k for k in range(pair.open_end, pair.close_start) if k in shown]
        receives_text = bool(inserted) and pair.open_end <= runs[0][0] < pair.close_start
        if visible and not receives_text and deleted.issuperset(visible):
            edits += [Edit(pair.open_start, pair.open_end, ""), Edit(pair.close_start, pair.close_end, "")]
    return _merge(edits)


def _common_words(a: str, b: str) -> int:
    """Length of the longest common prefix of a and b that ends at a word boundary in both."""

    def boundary(s: str, k: int) -> bool:
        return k in (0, len(s)) or not (s[k - 1].isalnum() and s[k].isalnum())

    k = 0
    while k < min(len(a), len(b)) and a[k] == b[k]:
        k += 1
    while k and not (boundary(a, k) and boundary(b, k)):
        k -= 1
    return k


def _merge(edits: list[Edit]) -> list[Edit]:
    """Sort, and join edits that touch, so the result never has overlaps."""
    out: list[Edit] = []
    for e in sorted(edits, key=lambda e: (e.start, e.end)):
        if out and e.start <= out[-1].end:
            last = out[-1]
            if e.start < last.end:
                raise ValueError(f"overlapping edits {last} and {e}")
            out[-1] = Edit(last.start, e.end, last.replacement + e.replacement)
        else:
            out.append(e)
    return out
