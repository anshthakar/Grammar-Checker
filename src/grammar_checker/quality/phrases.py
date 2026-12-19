"""Wordy phrases and shorter equivalents. An empty replacement means "delete it".

This list only nominates candidates. A phrase is reported when the language
model finds that the shorter wording reads at least as well in that sentence.
"""
from __future__ import annotations

import re

WORDY: dict[str, str] = {
    "in order to": "to",
    "so as to": "to",
    "due to the fact that": "because",
    "owing to the fact that": "because",
    "in view of the fact that": "because",
    "on account of the fact that": "because",
    "in spite of the fact that": "although",
    "despite the fact that": "although",
    "at this point in time": "now",
    "at the present time": "now",
    "at that point in time": "then",
    "in the event that": "if",
    "on the condition that": "if",
    "until such time as": "until",
    "in the near future": "soon",
    "prior to": "before",
    "subsequent to": "after",
    "with regard to": "about",
    "in regard to": "about",
    "with reference to": "about",
    "in close proximity to": "near",
    "in the vicinity of": "near",
    "a large number of": "many",
    "a great number of": "many",
    "a small number of": "a few",
    "the majority of": "most",
    "the vast majority of": "most",
    "is able to": "can",
    "are able to": "can",
    "am able to": "can",
    "has the ability to": "can",
    "have the ability to": "can",
    "on a daily basis": "daily",
    "on a weekly basis": "weekly",
    "on a regular basis": "regularly",
    "for the purpose of": "for",
    "for the reason that": "because",
    "in the process of": "",
    "it is important to note that": "",
    "it should be noted that": "",
    "it is worth noting that": "",
    "needless to say,": "",
    "each and every": "every",
    "first and foremost": "first",
    "as a matter of fact": "in fact",
    "in my opinion, i think": "I think",
    "take into consideration": "consider",
    "give consideration to": "consider",
    "make a decision": "decide",
    "past history": "history",
    "end result": "result",
    "final outcome": "outcome",
    "free gift": "gift",
    "added bonus": "bonus",
    "advance planning": "planning",
    "future plans": "plans",
    "basic fundamentals": "fundamentals",
    "unexpected surprise": "surprise",
    "new innovation": "innovation",
    "new innovations": "innovations",
    "close proximity": "proximity",
    "absolutely essential": "essential",
    "completely finished": "finished",
    "completely eliminate": "eliminate",
    "very unique": "unique",
    "combine together": "combine",
    "join together": "join",
    "return back": "return",
    "revert back": "revert",
    "repeat again": "repeat",
}

# Longest first, so "in close proximity to" wins over "close proximity".
PATTERN = re.compile(
    r"(?<![\w-])(?:"
    + "|".join(re.escape(p).replace(r"\ ", r"\s+") for p in sorted(WORDY, key=len, reverse=True))
    + r")(?![\w-])",
    re.IGNORECASE,
)
_ARTICLE = re.compile(r"\b(an?)\s+$", re.IGNORECASE)
_CONSONANT_SOUND = re.compile(r"(?:uni|use|usu|eu|one\b)", re.IGNORECASE)


def shorten(text: str, match: re.Match[str]) -> tuple[int, int, str]:
    """The (start, end, replacement) that applies the shorter wording cleanly.

    Keeps capitals, fixes a preceding a/an, and removes the gap left by a deletion.
    """
    start, end = match.span()
    phrase = match.group()
    new = WORDY[" ".join(phrase.lower().split())]
    if not new:
        while end < len(text) and text[end].isspace():
            end += 1
        if phrase[0].isupper() and end < len(text):
            new = text[end].upper()
            end += 1
        return start, end, new
    article = _ARTICLE.search(text, 0, start)
    if article:
        vowel = new[0].lower() in "aeiou" and not _CONSONANT_SOUND.match(new)
        fixed = "an" if vowel else "a"
        if article.group(1).lower() != fixed:
            fixed = fixed.capitalize() if article.group(1)[0].isupper() else fixed
            return article.start(1), end, f"{fixed} {new}"
    return start, end, new[0].upper() + new[1:] if phrase[0].isupper() else new
