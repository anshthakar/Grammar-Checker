# Grammar checker

A rule-based grammar and style checker. It parses each sentence with spaCy and reports the exact
grammatical relations behind every finding. Everything runs on your computer. The optional phrasing
suggestions use a small local language model and report the score behind each suggestion.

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

### Editor

```
uv run grammar-check --serve
```

This opens an editor in your browser at `http://127.0.0.1:8765/`. Text is checked as you type,
and Markdown formatting is kept when a fix is applied. Put the cursor in a marked word to see the
rule and the relations behind it. Alt+Enter applies the fix and Ctrl+Z undoes it. Use `--port` to
choose another port and `--no-browser` to start the editor without opening a browser. The server only
accepts connections from your own computer. [docs/editor.md](docs/editor.md) explains how fixes stay
on the right words while you type.

From Python:

```python
from grammar_checker import Checker

for finding in Checker().check("She don't like it."):
    print(finding.message, *finding.evidence, sep="\n  ")
```

## Develop

```
uv run --all-extras pytest
node --test "tests/js/*.test.mjs"
```

The Python tests run every example sentence through both spaCy models. The sentences are in
`tests/cases.py`. The JavaScript tests (Node 20 or later) cover how the editor tracks changes and
applies fixes.

- [docs/design.md](docs/design.md) explains the grammar rules, their measurements and their limits.
- [docs/quality.md](docs/quality.md) does the same for the phrasing signals, including why the
  smallest model was chosen.
- [docs/editor.md](docs/editor.md) explains how the editor keeps edits, the cursor, undo and
  formatting correct.
- `tools/evaluate.py`, `tools/calibrate.py` and `tools/evaluate_quality.py` reproduce the measurements.
- `tools/build_animacy.py` rebuilds the noun lists, which come from WordNet
  ([licence](src/grammar_checker/data/WORDNET_LICENSE)).
