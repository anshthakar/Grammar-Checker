# Quality signals (Milestone 2)

Grammar rules can't judge whether a sentence reads well. These three signals use a small language
model that runs on your computer. The model never writes or explains anything: it supplies one number
per word, the word's **surprise** in bits (how unlikely it is, given the words before it). Each
signal compares those numbers with limits measured on edited prose, and each finding shows the
numbers it compared.

| ID | Flags | Test |
|---|---|---|
| AWK001 | awkward phrasing | a word is far more surprising here than its rarity in general explains |
| WRD001 | wordy phrase | a listed phrase has a shorter form, and the next words read as well after it |
| CLR001 | dense sentence | total surprise is above 99% of edited sentences |

All three are suggestions, never errors. They are off by default: turn them on with
`grammar-check --quality`, after installing the extra packages with `uv sync --extra quality`.
The first run downloads the model (about 350 MB) to the Hugging Face cache. After that, no network is
used, and text never leaves the computer.

## How each signal decides

**AWK001: awkward phrasing.** Rare words are surprising anywhere, so raw surprise would just flag
vocabulary. The score subtracts the word's general rarity (from word frequency lists) from its
surprise in this sentence, leaving how much the *context* makes the word unlikely. Names, numbers,
words too rare to have a known frequency, parts of hyphenated compounds and each sentence's first
word are skipped. A word is flagged when its score is above 99.5% of words in edited prose
(8.1 bits).

```
1:11  suggestion  AWK001  Awkward phrasing
  “several reason”
  “reason” is an unexpected word after “several”. Check the word choice, the word order, or whether a word is missing.
  Why:
    reason [20.4 bits]                 how surprising the word is in this spot
    reason [12.2 bits]                 how surprising it is in general
    reason [+8.1 bits]                 the gap; 99.5% of words in edited prose score lower (limit 8.1)
```

The model reads left to right, so it notices a slip one word late: "several reason" is flagged at
*reason*. Every span therefore covers the flagged word and the one before it.

**WRD001: wordy phrases.** A list of about 70 phrases (in `quality/phrases.py`) proposes candidates
such as *in order to → to*. The model checks the swap in each sentence: it scores the next six
words after the original phrase and after the shorter form. The suggestion is made only if the
shorter form makes those words at most 1.5 bits per word harder to predict. Some cost is expected,
because a deleted phrase also removes context. The evidence shows both averages and the limit.

**CLR001: dense sentences.** Psycholinguistics research finds that reading time rises with a word's
surprise, so a sentence's total surprise estimates the effort of reading it. Sentences above 99% of
edited prose are flagged, with their three costliest words as evidence.

When a grammar rule reports an error on the same words, AWK001 is dropped: the error already
explains them.

## Choosing the model size

Five models were run on 250 real learner sentences from JFLEG. Each sentence has fluent rewrites by
people, so the test is whether the model prefers the rewrite and whether its highest score falls on
a word people changed.

| Model | Parameters | Prefers the rewrite | Top score on a changed word (chance 49%) | Time per sentence |
|---|---|---|---|---|
| **distilgpt2** (chosen) | 82M | 98% | **89%** | **37 ms** |
| gpt2 | 124M | 99% | 87% | 56 ms |
| SmolLM2-135M | 135M | 96% | 87% | 72 ms |
| SmolLM2-360M | 362M | 96% | 86% | 143 ms |
| Qwen3-0.6B | 596M | 94% | 72% | 236 ms |

These were run on a laptop processor (Intel Core 5 120U), with no GPU and one sentence at a time.

**Quality:** larger models were no better at this task, and the largest was worse. Their extra
knowledge makes unusual but correct text less surprising, which doesn't help here. With 250 sentences,
differences of 2–3 points are noise.

**Speed:** time grows roughly with size, and 37 ms is the only result fast enough to rescore a
paragraph between keystrokes.

**Masked models, also tested and rejected.** A masked model (distilroberta-base, roberta-base) sees
words on both sides, so it could in principle catch a slip at the word itself and suggest a
replacement. At equal false-alarm rates it flagged 12% of learner sentences against distilgpt2's 8%.
But it took about 590 ms per sentence, 15 times longer. It caught 1 of 7 hand-written learner errors,
and its suggested word matched a human correction only 26% of the time.

## How well it works

These figures come from data never used to set a limit: the Brown files not used for calibration,
and the JFLEG test split (300 learner sentences, up to four rewrites each).

| Limit (percentile of edited words) | Learner sentences flagged | Fluent rewrites flagged | Span touches a word people changed (chance ~52%) |
|---|---|---|---|
| 98 | 60% | 17.8% | 91% |
| 99 | 37% | 7.2% | 97% |
| **99.5** (used) | **19%** | **2.7%** | **99%** |
| 99.8 | 7% | 0.7% | 100% |

**What it finds.** At the chosen limit, a flagged span almost always points at a real problem. Most
learner errors go unflagged. The best catches are correctly spelled wrong words, which a spell checker
can't find: "take a **choose**", "**pier** pressure", "will be **save**". Many other flags are
misspellings common enough to be in the frequency lists ("whcih", "somthing").

**False alarms.** Edited prose gets 4.4 AWK001 flags per 1,000 words. In 1961 Brown text, most are
period idiom or deliberate style.

**Wordiness and density have no labelled test data.** WRD001 made 4 suggestions in 18,792 words of
Brown, all reasonable. CLR001 flagged 8 sentences: most are long literary sentences, plus two lists of
racehorse results, which are hard to read but are lists. Treat both as unmeasured.

**Speed** (same laptop): loading takes about 4 seconds. A 63-word paragraph takes 145 ms (median) and
556 ms at the 95th percentile. Scores are cached by sentence and the sentence before it, so a paragraph
whose text hasn't changed returns in 13 ms.

## Reproducing

```
uv sync --all-groups --all-extras
uv run python tools/calibrate.py <nltk-dir>          # writes quality/calibration.json
uv run python tools/evaluate_quality.py <nltk-dir>   # the numbers above
```

`calibration.json` records the model name and the exact revision it was measured with. A test fails
if the configured model changes and calibration isn't rerun.

## Known limits

- **The model is from 2019, trained on web text, and its sense of normal is informal English.**
  Limits are calibrated on Brown, edited American prose from 1961, so very modern or technical writing
  may be flagged more often.
- **Only words before the flagged word are considered.** A word that is wrong because of what follows
  it is caught late or not at all ("since ten years").
- **The phrase list decides which wordy phrases are considered.** The model only confirms them.
  Wordiness outside the list isn't found.
- **Dense-sentence flags correlate strongly with length,** which is partly the point: long sentences
  do take more effort to read.
