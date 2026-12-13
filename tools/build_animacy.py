"""Regenerate src/grammar_checker/data/nouns_{animate,inanimate}.txt from WordNet.

Run: uv run --group data python tools/build_animacy.py <nltk-download-dir>

A noun is ANIMATE if either of its two most frequent common-noun senses is a
person, animal or group (groups such as "committee" can act). It is INANIMATE
if it is in WordNet and is not animate. Nouns in neither file are unknown, and
the modifier rules stay silent about them.
"""
import sys
from pathlib import Path

import nltk

ACTORS = {"noun.person", "noun.animal", "noun.group"}


def main() -> None:
    download_dir = sys.argv[1]
    nltk.data.path.insert(0, download_dir)
    nltk.download("wordnet", download_dir=download_dir, quiet=True)
    from nltk.corpus import wordnet as wn

    animate, inanimate = set(), set()
    for lemma in wn.all_lemma_names(pos="n"):
        if not (lemma.isalpha() and lemma.isascii()):
            continue
        senses = [s for s in wn.synsets(lemma, pos="n") if not s.instance_hypernyms()][:2]
        if senses:
            actor = any(s.lexname() in ACTORS for s in senses)
            (animate if actor else inanimate).add(lemma.lower())

    out = Path(__file__).parent.parent / "src" / "grammar_checker" / "data"
    for name, words in (("animate", animate), ("inanimate", inanimate - animate)):
        header = "# Derived from WordNet 3.0, (c) Princeton University. See tools/build_animacy.py\n"
        (out / f"nouns_{name}.txt").write_text(header + "\n".join(sorted(words)) + "\n", encoding="utf-8", newline="\n")
        print(name, len(words))


if __name__ == "__main__":
    main()
