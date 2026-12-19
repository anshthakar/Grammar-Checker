"""Measure how surprising edited prose is, and write quality/calibration.json.

Run: uv run --extra quality --group data python tools/calibrate.py <nltk-download-dir>

Uses every other file of the Brown corpus; tools/evaluate_quality.py uses the rest.
"""
from __future__ import annotations

import json
import random
import sys
from collections.abc import Iterator
from pathlib import Path

import nltk
import spacy
from nltk.tokenize.treebank import TreebankWordDetokenizer

from grammar_checker.engine import DEFAULT_MODEL
from grammar_checker.quality import LM_NAME, LM_REVISION, awkward_candidates
from grammar_checker.quality.lm import LanguageModel

PERCENTILES = [50, 75, 90, 95, 98, 99, 99.5, 99.8, 99.9, 99.95, 99.99]
detokenize = TreebankWordDetokenizer().detokenize


def paragraphs(nltk_dir: str, half: int, count: int) -> Iterator[str]:
    """`count` random paragraphs from the even (0) or odd (1) files of the corpus."""
    nltk.data.path.insert(0, nltk_dir)
    nltk.download("brown", download_dir=nltk_dir, quiet=True)
    from nltk.corpus import brown

    pool = [p for name in brown.fileids()[half::2] for p in brown.paras(name)]
    for p in random.Random(0).sample(pool, count):
        text = " ".join(detokenize(s) for s in p)
        for a, b in (("``", '"'), ("''", '"'), (" ;", ";"), (";;", ";"), ("??", "?"), ("!!", "!"), (" .", "."), (" ,", ",")):
            text = text.replace(a, b)
        yield text


def quantiles(values: list[float]) -> list[float]:
    values = sorted(values)
    return [round(values[min(int(len(values) * p / 100), len(values) - 1)], 2) for p in PERCENTILES]


def main() -> None:
    nlp, lm = spacy.load(DEFAULT_MODEL), LanguageModel(LM_NAME, LM_REVISION)
    excess, totals = [], []
    for doc in nlp.pipe(paragraphs(sys.argv[1], half=0, count=1200)):
        previous = ""
        for sent in doc.sents:
            words = lm.score(sent.text, previous)
            previous = sent.text
            if len(words) >= 3:
                excess += [w.excess for _, w in awkward_candidates(sent, words)]
                totals.append(sum(w.bits for w in words))
    data = {
        "model": LM_NAME,
        "revision": LM_REVISION,
        "source": "Brown corpus, even-numbered files",
        "words": len(excess),
        "sentences": len(totals),
        "percentiles": PERCENTILES,
        "word_excess": quantiles(excess),
        "sentence_bits": quantiles(totals),
    }
    out = Path(__file__).parent.parent / "src" / "grammar_checker" / "quality" / "calibration.json"
    out.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(data))


if __name__ == "__main__":
    main()
