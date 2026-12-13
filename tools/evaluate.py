"""Measure the rules on text nobody wrote for them: the Brown corpus.

Run: uv run --group data python tools/evaluate.py <nltk-download-dir> [--model M] [--seed N] [--show RULE]

1. Flags on edited prose. Agreement errors are rare in it, so SVA flags are
   mostly false alarms (a few are real errors or dialect in the source).
2. Agreement recall: flip one is/are, was/were or has/have per sentence, picked
   by Brown's hand-assigned tags, and see whether that verb is flagged.
3. The same two measures for a baseline that has part-of-speech tags but no
   parse: the verb must agree with the nearest noun or pronoun before it.
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from collections import Counter

import nltk
from nltk.tokenize.treebank import TreebankWordDetokenizer

from grammar_checker import Checker

GENRES = ("news editorial reviews hobbies lore belles_lettres government learned fiction humor").split()
FLIP = {"is": "are", "are": "is", "was": "were", "were": "was", "has": "have", "have": "has"}
VERB_TAGS = {"BEZ", "BER", "BEDZ", "BED", "HVZ", "HV"}
SINGULAR_PRONOUNS = {"he", "she", "it", "this", "that"}
detokenize = TreebankWordDetokenizer().detokenize


def baseline(checker: Checker, text: str) -> list[tuple[int, int]]:
    """Spans of is/are/was/were/has/have that disagree with the nearest noun to the left."""
    doc = checker.nlp(text)
    flagged = []
    for verb in doc:
        if verb.lower_ not in FLIP or verb.tag_ not in ("VBZ", "VBP", "VBD"):
            continue
        noun = next((t for t in reversed(doc[: verb.i]) if t.tag_ in ("NN", "NNS", "NNP", "PRP")), None)
        if noun is None or noun.lower_ == "i":
            continue
        singular = noun.lower_ in SINGULAR_PRONOUNS if noun.tag_ == "PRP" else noun.tag_ != "NNS"
        if singular != (verb.lower_ in ("is", "was", "has")):
            flagged.append((verb.idx, verb.idx + len(verb)))
    return flagged


def clean_sentences(corpus, seed: int, per_genre: int) -> list[str]:
    rng = random.Random(seed)
    out = []
    for genre in GENRES:
        for words in rng.sample(list(corpus.sents(categories=genre)), per_genre):
            if len(words) >= 4:
                text = detokenize(words).replace("``", '"').replace("''", '"')
                out.append(text.replace(" ;", "").replace(" .", ".").replace(" ,", ","))
    return out


def flipped_sentences(corpus, seed: int, count: int) -> list[tuple[str, str]]:
    """(sentence with one wrong verb, that verb)"""
    sentences = list(corpus.tagged_sents())
    random.Random(seed).shuffle(sentences)
    out = []
    for s in sentences:
        hits = [i for i, (w, t) in enumerate(s) if w in FLIP and t in VERB_TAGS]
        if not 5 <= len(s) <= 30 or len(hits) != 1 or hits[0] == 0 or s[hits[0] - 1][0] == "I":
            continue
        i = hits[0]
        if any(tag[:2] in ("MD", "TO", "DO") for _, tag in s[max(0, i - 4) : i]):
            continue
        words = [w for w, _ in s]
        words[i] = FLIP[words[i]]
        out.append((detokenize(words), words[i]))
        if len(out) == count:
            break
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("nltk_dir")
    p.add_argument("--model", default="en_core_web_lg")
    p.add_argument("--seed", type=int, default=777)
    p.add_argument("--per-genre", type=int, default=400)
    p.add_argument("--show", action="append", default=[], help="print findings whose rule id starts with this")
    args = p.parse_args()
    nltk.data.path.insert(0, args.nltk_dir)
    nltk.download("brown", download_dir=args.nltk_dir, quiet=True)
    from nltk.corpus import brown

    checker = Checker(args.model)
    clean = clean_sentences(brown, args.seed, args.per_genre)
    words = sum(len(s.split()) for s in clean)
    checker.check("Warm up.")
    started = time.perf_counter()
    counts: Counter[str] = Counter()
    for s in clean:
        for f in checker.check(s):
            counts[f.rule_id] += 1
            if f.rule_id.startswith(tuple(args.show)):
                print(f"{f.rule_id}  {f.message}\n    {s}")
    elapsed = time.perf_counter() - started
    agreement = sum(n for rule, n in counts.items() if rule.startswith("SVA"))
    print(f"{args.model}, seed {args.seed}")
    print(f"clean prose: {len(clean)} sentences, {words} words, {1000 * elapsed / len(clean):.1f} ms/sentence")
    for rule, n in sorted(counts.items()):
        print(f"  {rule}  {n}")
    print(f"agreement flags on clean prose: rules {agreement}, baseline {sum(len(baseline(checker, s)) for s in clean)}")

    flipped = flipped_sentences(brown, args.seed, 1000)
    ours = sum(
        any(f.rule_id.startswith("SVA") and s[f.start : f.end] == verb for f in checker.check(s))
        for s, verb in flipped
    )
    theirs = sum(any(s[a:b] == verb for a, b in baseline(checker, s)) for s, verb in flipped)
    print(f"flipped verbs caught, of {len(flipped)}: rules {ours}, baseline {theirs}")


if __name__ == "__main__":
    main()
