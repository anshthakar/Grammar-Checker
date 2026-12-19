# Rule engine design (Milestone 1)

The checker finds grammar problems by matching patterns in a dependency parse. No language model
makes or words any decision. The optional phrasing signals, which do use a local model, are separate
code and are described in [quality.md](quality.md). This document covers how the rules are built, why they need a parse,
how well they work, and where they fail.

## How a check runs

1. **Split into blocks** (`engine.py`). Headings, list items and paragraphs are parsed separately, and
   fenced code is skipped. Line breaks inside a paragraph become spaces one for one, so every offset
   still points into the original text. Milestone 3 depends on this.
2. **Parse** each block with spaCy.
3. **Run the detectors** (`rules/`) on each sentence. A detector is a plain function from a sentence
   to findings.

Each finding has a rule ID, a span, a message, optional edits and a list of **evidence**. Evidence is
one of three kinds:

| Kind | Example | Meaning |
|---|---|---|
| arc | `list ─nsubj→ are` | a relation in the parse |
| feature | `list [NN]` | a fact about one word, such as its tag |
| lexicon | `trees [WordNet animacy]` | a word-list lookup, with the list named |

A `Finding` without evidence raises an exception, so an unexplained suggestion can't be produced.

## The rules

| ID | Finds | Pattern |
|---|---|---|
| SVA001 | disagreement | `nsubj`/`nsubjpass` → finite verb or its first `aux` |
| SVA002 | compound subject | subject + `cc` + `conj` |
| SVA003 | "there is many" | `expl` + `attr` |
| SVA004 | "each … have" | `nsubj` is a singular indefinite pronoun |
| SVA005 | "people who works" | `who/that/which` as `nsubj` of a `relcl`; number comes from the noun above |
| MOD001 | dangling participle | opening `advcl` with no subject |
| MOD002 | "After reading …, the movie" | opening `prep` → `pcomp` |
| MOD003 | dangling infinitive | opening *to* + `advcl`, passive main clause |
| MOD004 | misplaced *only* | limiter is `advmod` of a verb whose `dobj` has a number |
| PAS001 / PAS002 | passive with / without a doer | `nsubjpass` + `auxpass`, with / without `agent` → `pobj` |
| FRG001 | stranded subordinate clause | `ROOT` has a subordinating `mark` |
| FRG002 | no finite verb | `ROOT` is `VBG`/`VBN` with no `aux` |
| FRG003 | bare noun phrase | `ROOT` is a noun |
| FRG004 | stranded relative clause | *which/who* opens the `ROOT` clause |

Agreement is an error, modifiers and fragments are warnings, and passive voice and MOD004 are
suggestions. Passive voice is never reported as a mistake.

### Design choices

- **When unsure, say nothing.** The function that works out a subject's number can return "unknown",
  and then no rule fires. Collective nouns ("the team are"), amounts ("ten dollars is"), and
  ambiguous relative clauses ("the list of items that …") all take this path.
- **Structure and vocabulary are separate.** Rules hold the tree patterns. Every word list is in
  `lexicon.py`, and any rule that consults one to flag something says so in its evidence.
- **Known parser habits are handled by name.** For example, spaCy labels "the store is closed" as a
  passive, so a list of stative participles filters it. Comments in the rules give a sentence for each.

## Why a dependency parse is necessary

**Regular expressions** see characters. "The **list** of items **are**" and "The **items** on the list
**are**" both put a noun before *are*; only one is wrong, and nothing in the surface pattern says which
noun is the subject.

**Part-of-speech tags** say what each word is, not what it is attached to. The best a tag-only rule can
do for agreement is compare the verb with the nearest noun. We measured that baseline against the
rules, using the same tagger:

| | Flags on 3,834 edited sentences (lower is better) | Flipped verbs caught, of 1,000 |
|---|---|---|
| Nearest noun (tags only) | 330 | **790** |
| Dependency rules | **44** | 741 |

The baseline catches slightly more errors, because the subject usually is the nearest noun and it never
holds back. But it raises about seven and a half times as many flags on text that is nearly all correct. The parse
is what makes the output trustworthy, not what makes it catch more.

The other rules have no tag-only version at all, because the relation is the error:

- **Dangling modifiers** depend on which noun is the main clause's subject.
- **Fragments** depend on whether a verb governs the sentence or sits inside a subordinate clause.
  "The man who **lives** next door." contains a perfectly good finite verb.
- **Passives** with a doer need `agent`, which separates "thrown by John" from "parked by the river".

**What the parse can't do** is judge meaning. "Walking down the street, **I** admired the trees" and
"Walking down the street, **the trees** looked beautiful" have the same shape. MOD001 and MOD002
therefore add two lookups: is the action one that needs a person or animal, and is the subject a thing?
The second uses noun lists derived from WordNet. The evidence always shows both.

## How well it works

`tools/evaluate.py` measures the rules on the Brown corpus, which is edited American prose from 1961.

| Seed 777 | `en_core_web_sm` (default) | `en_core_web_lg` |
|---|---|---|
| Download size | 12 MB | 382 MB |
| Agreement flags, 74,871 words | 44 | 42 |
| Flipped verbs caught, of 1,000 | 741 | 747 |
| Fragment flags | 13 | 16 |
| Time per sentence (CPU, one call each) | 7.4 ms | 7.5 ms |

The small model is the default because the large one is 30 times the download for almost the same result.

- **False alarms.** On our reading of the large model's output, about 11 of its 42 agreement flags are real: source errors ("Britain's
  plans … **was** announced") or dialect in dialogue ("he **don't**"). That leaves roughly one false
  alarm per 2,400 words. Most come from misparsed sentences.
- **Recall.** About three quarters of flipped verbs are caught. Some misses are deliberate silence, and
  a few flips produce correct English ("if it were true").
- **Passive voice.** In a hand check of 64 flags from a separate sample, nearly all were true passives.
- **Not measured:** recall for the modifier and fragment rules. They have only the test suite behind them.

Treat these as estimates. Several rules were adjusted after reading output from other Brown samples, and
the seed 777 sample overlaps those samples in part, so results on unrelated text may be worse. The recall test also covers only
*be* and *have*.

## Known limits

- **Parser errors pass through.** If spaCy reads "the phone rang" as a noun phrase, no rule can see
  a subject. One such sentence is kept in the tests as an expected failure.
- **Animate subjects hide dangling modifiers.** "While driving home, a deer crossed the road" is not flagged.
- ***Run* is not on the list of actions that need a person,** because software, engines and rivers run too.
- **Shared subjects are skipped.** In "She likes tea and drink coffee", *drink* has no subject of its own
  in the parse, so it isn't checked.
- **Fragments need a capital letter and end punctuation.** Anything else is treated as a heading, a list
  item or unfinished typing. Fragments of one or two words are also ignored.
- **Formal American usage is assumed** where a choice was needed ("neither of them **is**"), except that
  collective nouns accept both forms.
