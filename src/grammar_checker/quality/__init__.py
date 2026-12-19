"""Writing-quality signals from a small language model that runs locally.

Separate from the grammar rules: nothing in `grammar_checker.rules` imports this
package, and it needs the optional `quality` dependencies.

The model never writes text or explains itself. It only supplies a number, the
surprise of each word in bits. Every decision is a comparison of those numbers
with a threshold measured on edited prose (`calibration.json`), and every
finding shows the numbers it compared.
"""
from __future__ import annotations

import json
from bisect import bisect_right
from collections.abc import Iterator
from functools import cache
from importlib.resources import files

import spacy
from spacy.language import Language
from spacy.tokens import Span

from ..engine import DEFAULT_MODEL, shift, split_blocks
from ..models import Edit, Evidence, Finding, Severity
from ..rules import Rule
from .lm import JOINERS, RAREST_BITS, LanguageModel, Word
from .phrases import PATTERN, shorten

LM_NAME = "distilbert/distilgpt2"
LM_REVISION = "2290a62682d06624634c1f46a6ad5be0f47f38aa"

SIGNALS: dict[str, Rule] = {
    r.id: r
    for r in (
        Rule("AWK001", "Awkward phrasing", Severity.SUGGESTION,
             "a word is far more surprising here than its overall rarity explains"),
        Rule("WRD001", "Wordy phrase", Severity.SUGGESTION,
             "a listed phrase has a shorter form, and the words after it read as well with that form"),
        Rule("CLR001", "Dense sentence", Severity.SUGGESTION,
             "the sentence's total surprise is higher than in nearly all edited sentences"),
    )
}

# How unusual a score must be, compared with edited prose, to be reported.
AWKWARD_PERCENTILE = 99.5  # of words
DENSE_PERCENTILE = 99.0  # of sentences
# The shorter wording may make the next words at most this much harder (bits per word).
# Some cost is expected: a deleted phrase also took away context that made the next
# words predictable. 1.5 accepts "It is important to note that the results ..." -> "The results"...
WORDY_MARGIN = 1.5
WORDS_COMPARED = 6


@cache
def calibration() -> dict:
    return json.loads(files(__package__).joinpath("calibration.json").read_text(encoding="utf-8"))


def threshold(table: str, percentile: float) -> float:
    data = calibration()
    return data[table][data["percentiles"].index(percentile)]


def percentile_of(table: str, value: float) -> float:
    """The highest calibrated percentile that `value` reaches."""
    data = calibration()
    return data["percentiles"][max(bisect_right(data[table], value) - 1, 0)]


class QualityChecker:
    def __init__(self, spacy_model: str | Language = DEFAULT_MODEL, lm: LanguageModel | None = None):
        self.nlp = spacy.load(spacy_model) if isinstance(spacy_model, str) else spacy_model
        self.lm = lm or LanguageModel(LM_NAME, LM_REVISION)

    def check(self, text: str) -> list[Finding]:
        findings: list[Finding] = []
        blocks = ((block, offset) for offset, block in split_blocks(text))
        for doc, offset in self.nlp.pipe(blocks, as_tuples=True):
            previous = ""
            for sent in doc.sents:
                findings.extend(shift(f, offset + sent.start_char) for f in self._sentence(sent, previous))
                previous = sent.text
        return sorted(findings, key=lambda f: (f.start, f.end, f.rule_id))

    def _sentence(self, sent: Span, previous: str) -> Iterator[Finding]:
        """Findings with offsets relative to the sentence."""
        words = self.lm.score(sent.text, previous)
        wordy = list(self._wordy(sent.text, words, previous))
        yield from wordy
        yield from _awkward(sent, words)
        yield from _dense(sent, words)

    def _wordy(self, text: str, words: tuple[Word, ...], previous: str) -> Iterator[Finding]:
        for match in PATTERN.finditer(text):
            start, end, new = shorten(text, match)
            shorter = text[:start] + new + text[end:]
            after = [w for w in words if w.start >= end][:WORDS_COMPARED]
            moved = start + len(new) - end  # where text[end:] now begins, relative to before
            rescored = {w.start: w for w in self.lm.score(shorter, previous)}
            pairs = [(w, rescored[w.start + moved]) for w in after if w.start + moved in rescored]
            if not pairs:
                continue  # nothing follows, so there is nothing to compare
            before_bits = sum(a.bits for a, _ in pairs) / len(pairs)
            after_bits = sum(b.bits for _, b in pairs) / len(pairs)
            if after_bits > before_bits + WORDY_MARGIN:
                continue
            phrase = match.group()
            advice = f"“{new}” says the same thing" if new.strip() and len(new) > 1 else "the sentence works without it"
            span = (match.start(), match.end())
            yield Finding(
                "WRD001", Severity.SUGGESTION, *span,
                f"“{phrase}” is wordy here; {advice}.",
                (
                    Evidence("lexicon", phrase, *span, "wordy phrases", "listed with a shorter form"),
                    Evidence("score", phrase, *span, f"{before_bits:.1f} bits",
                             f"average surprise of the next {len(pairs)} word(s) as written"),
                    Evidence("score", phrase, *span, f"{after_bits:.1f} bits",
                             f"the same words after the shorter form (limit {before_bits + WORDY_MARGIN:.1f})"),
                ),
                (Edit(start, end, new),),
            )


def awkward_candidates(sent: Span, words: tuple[Word, ...]) -> list[tuple[int, Word]]:
    """Words whose surprise is meaningful.

    Leaves out names, numbers, words too rare to have a known frequency (which
    includes most typos), parts of compounds, and the word that opens the sentence.
    """
    text = sent.text

    def joined(w: Word) -> bool:
        return text[w.start - 1] in JOINERS or text[w.end : w.end + 1] in tuple(JOINERS)

    skip = {
        i
        for t in sent
        if t.pos_ in ("PROPN", "NUM", "X", "SYM") or t.ent_type_ or t.like_url or (t.is_title and not t.is_sent_start)
        for i in range(t.idx - sent.start_char, t.idx - sent.start_char + len(t))
    }
    return [
        (i, w) for i, w in enumerate(words)
        if i > 0 and w.rarity < RAREST_BITS and not joined(w) and skip.isdisjoint(range(w.start, w.end))
        and w.text[0].isalpha()  # an opening quote or bracket starts something new
    ]


def _awkward(sent: Span, words: tuple[Word, ...]) -> Iterator[Finding]:
    limit = threshold("word_excess", AWKWARD_PERCENTILE)
    for i, w in awkward_candidates(sent, words):
        if w.excess <= limit:
            continue
        before = words[i - 1]
        bare = w.text.rstrip(".,;:!?\"'”’)")
        end = w.start + len(bare)
        yield Finding(
            "AWK001", Severity.SUGGESTION, before.start, end,
            f"“{bare}” is an unexpected word after “{before.text}”. Check the word choice, "
            "the word order, or whether a word is missing.",
            (
                Evidence("score", bare, w.start, end, f"{w.bits:.1f} bits", "how surprising the word is in this spot"),
                Evidence("score", bare, w.start, end, f"{w.rarity:.1f} bits", "how surprising it is in general"),
                Evidence("score", bare, w.start, end, f"+{w.excess:.1f} bits",
                         f"the gap; {percentile_of('word_excess', w.excess)}% of words in edited prose score lower "
                         f"(limit {limit:.1f})"),
            ),
        )


def _dense(sent: Span, words: tuple[Word, ...]) -> Iterator[Finding]:
    total = sum(w.bits for w in words)
    limit = threshold("sentence_bits", DENSE_PERCENTILE)
    if total <= limit:
        return
    length = len(sent.text.rstrip())
    costliest = sorted(sorted(words, key=lambda w: w.bits, reverse=True)[:3], key=lambda w: w.start)
    yield Finding(
        "CLR001", Severity.SUGGESTION, 0, length,
        f"This sentence packs a lot into {len(words)} words, so it takes effort to read. Consider splitting it.",
        (
            Evidence("score", words[0].text + " …", 0, length, f"{total:.0f} bits",
                     f"total surprise; {percentile_of('sentence_bits', total)}% of edited sentences have less "
                     f"(limit {limit:.0f})"),
            *(Evidence("score", w.text, w.start, w.end, f"{w.bits:.1f} bits", "one of its three costliest words")
              for w in costliest),
        ),
    )


def merge(rule_findings: list[Finding], quality_findings: list[Finding]) -> list[Finding]:
    """Combine both lists. A grammar error already explains an odd word, so AWK001 yields to it."""
    errors = [f for f in rule_findings if f.severity is Severity.ERROR]
    kept = [
        q for q in quality_findings
        if q.rule_id != "AWK001" or not any(q.start < e.end and e.start < q.end for e in errors)
    ]
    return sorted([*rule_findings, *kept], key=lambda f: (f.start, f.end, f.rule_id))
