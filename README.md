# Grammar checker

A rule-based grammar and style checker. It parses each sentence with spaCy and reports the exact
grammatical relations behind every finding. It runs locally and uses no language model.

## Set up

Needs [uv](https://docs.astral.sh/uv/), which installs the right Python for you.

```
uv sync
```

For the optional phrasing suggestions (`--quality`), add the extra packages:

```
uv sync --extra quality
```

`uv sync` also downloads the spaCy models: the 12 MB default, and a 382 MB one used only by the tests.
To skip the test tools, run `uv sync --no-dev`.

## Use

```
uv run grammar-check essay.txt
uv run grammar-check --text "The list of items are on the desk."
```

```
1:19  error  SVA001  Subject-verb agreement
  “are”
  The subject “list” is singular, so “are” should be “is”.
  Why:
    list ─nsubj→ are                   this is the verb's subject
    list [NN]                          singular noun
    items ─pobj→ of                    nearer to the verb, but only the object of a preposition
    are [VBP]                          the verb form is plural
```

| Option | Effect |
|---|---|
| `--json` | print findings as JSON, including offsets, evidence and edits |
| `--quality` | also flag awkward, wordy or dense phrasing, using a local language model ([how it works](docs/quality.md)) |
| `--disable PAS002` | turn a rule off (repeatable) |
| `--model en_core_web_lg` | use the larger spaCy model |
| `--rules` | list every rule and its pattern |

The exit status is 0 when there are no errors, 1 when there are, and 2 if the check couldn't run.

From Python:

```python
from grammar_checker import Checker

for finding in Checker().check("She don't like it."):
    print(finding.message, *finding.evidence, sep="\n  ")
```

## Develop

```
uv run --all-extras pytest
```

The tests run every example sentence through both spaCy models. The sentences are in `tests/cases.py`.

- [docs/design.md](docs/design.md) explains the grammar rules, their measurements and their limits.
- [docs/quality.md](docs/quality.md) does the same for the phrasing signals, including why the
  smallest model was chosen.
- `tools/evaluate.py`, `tools/calibrate.py` and `tools/evaluate_quality.py` reproduce the measurements.
- `tools/build_animacy.py` rebuilds the noun lists, which come from WordNet
  ([licence](src/grammar_checker/data/WORDNET_LICENSE)).
