"""Measure the quality signals on text that was not used to calibrate them.

Run: uv run --extra quality --group data python tools/evaluate_quality.py <nltk-download-dir> [--show AWK]

1. Clean prose: the odd-numbered Brown files. Flags here are mostly false alarms.
2. JFLEG (test split): real learner sentences, each with up to four fluent
   rewrites by people. How often is the original flagged, how often are the
   rewrites, and does the flagged span touch words that people changed?
3. Speed.
"""
from __future__ import annotations

import argparse
import difflib
import statistics
import sys
import time
from collections import Counter

import pyarrow.parquet as pq
import spacy
from calibrate import detokenize, paragraphs
from huggingface_hub import hf_hub_download

import grammar_checker.quality as quality
from grammar_checker.engine import DEFAULT_MODEL
from grammar_checker.quality.lm import LanguageModel


def jfleg(count: int) -> list[tuple[str, list[str]]]:
    path = hf_hub_download("jhu-clsp/jfleg", "data/test-00000-of-00001.parquet", repo_type="dataset")
    out = []
    for row in pq.read_table(path).to_pylist():
        source, *rewrites = (
            detokenize(s.split()).replace(" .", ".").replace(" ,", ",").strip()
            for s in (row["sentence"], *row["corrections"])
        )
        if len(source.split()) >= 5 and all(r and r != source for r in rewrites):
            out.append((source, rewrites))
    return out[:count]


def changed_words(source: str, rewrites: list[str]) -> set[int]:
    """Indices of source words that at least half of the rewriters changed, or that follow an insertion."""
    words = source.split()
    votes: Counter[int] = Counter()
    for r in rewrites:
        for op, i, j, _, _ in difflib.SequenceMatcher(None, words, r.split(), autojunk=False).get_opcodes():
            if op != "equal":
                votes.update(range(i, max(j, i + 1)))
    return {i for i, v in votes.items() if i < len(words) and v * 2 >= len(rewrites)}


def word_indices(text: str, start: int, end: int) -> set[int]:
    out, position = set(), 0
    for i, w in enumerate(text.split()):
        position = text.index(w, position)
        if position < end and start < position + len(w):
            out.add(i)
        position += len(w)
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("nltk_dir")
    p.add_argument("--paragraphs", type=int, default=400)
    p.add_argument("--sentences", type=int, default=300)
    p.add_argument("--show", action="append", default=[], help="print findings whose id starts with this")
    args = p.parse_args()

    started = time.perf_counter()
    nlp = spacy.load(DEFAULT_MODEL)
    checker = quality.QualityChecker(nlp, LanguageModel(quality.LM_NAME, quality.LM_REVISION))
    checker.check("Warm up.")
    print(f"load: {time.perf_counter() - started:.1f} s")

    clean = list(paragraphs(args.nltk_dir, half=1, count=args.paragraphs))
    words = sum(len(t.split()) for t in clean)
    times, counts = [], Counter()
    for text in clean:
        started = time.perf_counter()
        findings = checker.check(text)
        times.append(1000 * (time.perf_counter() - started))
        for f in findings:
            counts[f.rule_id] += 1
            if f.rule_id.startswith(tuple(args.show)):
                print(f"{f.rule_id}  [{text[f.start:f.end][:80]}]  {f.evidence[-1]}\n    {text[max(0, f.start-80):f.end+60]}")
    print(f"clean prose: {words} words, {dict(counts)}")
    print(f"per paragraph of {words / len(clean):.0f} words: median {statistics.median(times):.0f} ms, "
          f"95th percentile {sorted(times)[int(.95 * len(times))]:.0f} ms")
    started = time.perf_counter()
    for text in clean[-20:]:
        checker.check(text)
    print(f"unchanged paragraph (cached): {1000 * (time.perf_counter() - started) / 20:.0f} ms")

    pairs = jfleg(args.sentences)
    for percentile in (98, 99, 99.5, 99.8):
        quality.AWKWARD_PERCENTILE = percentile
        flagged = rewrites_flagged = rewrites_total = hits = spans = 0
        chance = 0.0
        for source, rewrites in pairs:
            changed = changed_words(source, rewrites)
            found = [f for f in checker.check(source) if f.rule_id == "AWK001"]
            flagged += bool(found)
            for f in found:
                touched = word_indices(source, f.start, f.end)
                spans += 1
                hits += bool(touched & changed)
                # A random span of the same length, placed anywhere in the sentence.
                n, k = len(source.split()), len(touched)
                places = [set(range(i, i + k)) for i in range(n - k + 1)]
                chance += sum(bool(s & changed) for s in places) / len(places)
            for r in rewrites:
                rewrites_total += 1
                rewrites_flagged += any(f.rule_id == "AWK001" for f in checker.check(r))
        print(f"JFLEG at {percentile}%: originals flagged {flagged / len(pairs):.0%}, rewrites flagged "
              f"{rewrites_flagged / rewrites_total:.1%}, span on a changed word {hits / max(spans, 1):.0%} "
              f"of {spans} (chance {chance / max(spans, 1):.0%})")


if __name__ == "__main__":
    main()
