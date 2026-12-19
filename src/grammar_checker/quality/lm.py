"""A small language model that runs on this machine and reports surprise per word.

Surprise is -log2 P(word | everything before it), in bits. Text is only ever
sent to the local model. The network is used once, to download the weights.
"""
from __future__ import annotations

import math
import os
import re
from collections import OrderedDict
from dataclasses import dataclass

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer
from wordfreq import word_frequency

# Below one use per hundred million words, frequency estimates are meaningless.
RAREST = 1e-8
RAREST_BITS = -math.log2(RAREST)
MAX_TOKENS = 1024
# Dashes and slashes end a word; otherwise "ideas--an" counts as one wildly unlikely word.
JOINERS = "-–—/"
_WORD = re.compile(rf"[^\s{re.escape(JOINERS)}]+")
CACHE_SIZE = 2048


@dataclass(frozen=True)
class Word:
    text: str
    start: int
    end: int
    bits: float  # surprise in context
    rarity: float  # surprise out of context: -log2 of the word's overall frequency

    @property
    def excess(self) -> float:
        """How much less likely the context makes the word than it is in general."""
        return self.bits - self.rarity


class LanguageModel:
    def __init__(self, name: str, revision: str | None = None):
        self.name = name
        try:
            self._load(name, revision, local_files_only=True)
        except OSError:
            self._load(name, revision, local_files_only=False)
        self._cache: OrderedDict[tuple[str, str], tuple[Word, ...]] = OrderedDict()

    def _load(self, name: str, revision: str | None, local_files_only: bool) -> None:
        options = {"revision": revision, "local_files_only": local_files_only}
        self._tokenizer = AutoTokenizer.from_pretrained(name, **options)
        self._model = AutoModelForCausalLM.from_pretrained(name, dtype=torch.float32, **options).eval()
        bos = self._tokenizer.bos_token_id
        self._bos = bos if bos is not None else self._tokenizer.eos_token_id

    def score(self, text: str, context: str = "") -> tuple[Word, ...]:
        """Score each word of `text` (split at spaces, dashes and slashes), read after `context`."""
        key = (context, text)
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        words = self._score(text, context)
        self._cache[key] = words
        if len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)
        return words

    def _score(self, text: str, context: str) -> tuple[Word, ...]:
        prefix = f"{context.strip()} " if context.strip() else ""
        encoded = self._tokenizer(prefix + text, return_offsets_mapping=True, add_special_tokens=False)
        ids, offsets = encoded["input_ids"][:MAX_TOKENS], encoded["offset_mapping"][:MAX_TOKENS]
        if not ids:
            return ()
        with torch.inference_mode():
            logits = self._model(torch.tensor([[self._bos, *ids[:-1]]])).logits[0]
            chosen = logits.log_softmax(-1)[torch.arange(len(ids)), torch.tensor(ids)]
        bits = (-chosen / math.log(2)).tolist()

        out = []
        token = 0
        for match in _WORD.finditer(text):
            start, end = match.start() + len(prefix), match.end() + len(prefix)
            while token < len(ids) and offsets[token][1] <= start:
                token += 1
            first = token
            total = 0.0
            while token < len(ids) and offsets[token][0] < end:
                total += bits[token]
                token += 1
            if token == first or offsets[token - 1][1] < end:
                break  # past MAX_TOKENS
            out.append(Word(match.group(), match.start(), match.end(), total, rarity(match.group())))
        return tuple(out)


def rarity(word: str) -> float:
    bare = re.sub(r"^\W+|\W+$", "", word)
    return -math.log2(max(word_frequency(bare, "en") if bare else 0, RAREST))
