"""Inline Markdown: findings land on the right characters, and edits never break formatting."""
import pytest

from grammar_checker import apply_edits
from grammar_checker.markup import project, source_edits
from grammar_checker.models import Edit


@pytest.mark.parametrize("source, prose", [
    ("plain text", "plain text"),
    ("The **list** of items", "The list of items"),
    ("an *emphasised* word and _another_ one", "an emphasised word and another one"),
    ("***both*** and ~~struck~~", "both and struck"),
    ("run `ls -la` now", "run ls -la now"),
    ("see [the docs](https://example.com/a_b) here", "see the docs here"),
    ('see [the docs](https://x.org "Title") here', "see the docs here"),
    ("an ![alt text](img.png) image", "an alt text image"),
    (r"a \*literal\* star", "a *literal* star"),
    ("snake_case_name stays", "snake_case_name stays"),
    ("2 * 3 * 4 is maths", "2 * 3 * 4 is maths"),
    ("an *unclosed emphasis", "an *unclosed emphasis"),
    ("a ~single~ tilde", "a ~single~ tilde"),
    ("", ""),
])
def test_projection(source, prose):
    p = project(source)
    assert p.prose == prose
    assert [source[k] for k in p.positions] == list(prose)


def fix(source: str, prose_old: str, replacement: str, occurrence: int = 0) -> str:
    p = project(source)
    start = -1
    for _ in range(occurrence + 1):
        start = p.prose.index(prose_old, start + 1)
    return apply_edits(source, source_edits(p, Edit(start, start + len(prose_old), replacement)))


@pytest.mark.parametrize("source, old, new, expected", [
    # Formatting around the edit stays around the new text.
    ("The list **are** long.", "are", "is", "The list **is** long."),
    ("The *list of items are* long.", "are", "is", "The *list of items is* long."),
    ("[They was](http://x.org) late.", "was", "were", "[They were](http://x.org) late."),
    # An edit across a marker boundary changes only the words that differ.
    ("We left *in order* to go.", "in order to", "to", "We left to go."),
    ("We left in *order to* go.", "in order to", "to", "We left *to* go."),
    ("It was an **unexpected** surprise.", "an unexpected surprise", "a surprise", "It was a surprise."),
    ("It was an unexpected **surprise**.", "an unexpected surprise", "a surprise", "It was a **surprise**."),
    # Moving a word: the formatted number keeps its own formatting.
    ("He only ate *three* apples.", None, None, "He ate only *three* apples."),
    # Inserting at a formatted word goes outside it.
    ("Ate *three*.", "", "only ", "Ate only *three*."),
    # Deleting everything inside a span deletes its markers too.
    ("This is *very* good.", "very ", "", "This is good."),
    ("Click [here](u) now.", "here ", "", "Click now."),
    ("It is ***very*** good.", "very ", "", "It is good."),
    # Unformatted text: the edit passes through unchanged.
    ("They was late.", "was", "were", "They were late."),
])
def test_edits_keep_formatting(source, old, new, expected):
    if old is None:  # MOD004 sends two edits: delete "only ", insert it before the number
        p = project(source)
        only = p.prose.index("only ")
        three = p.prose.index("three")
        edits = [*source_edits(p, Edit(only, only + 5, "")), *source_edits(p, Edit(three, three, "only "))]
        assert apply_edits(source, edits) == expected
    elif old == "":
        p = project(source)
        at = p.prose.index("three")
        assert apply_edits(source, source_edits(p, Edit(at, at, new))) == expected
    else:
        assert fix(source, old, new) == expected


def test_unformatted_edit_is_not_trimmed():
    """The edit shown to the user stays readable: "was" -> "were", not "as" -> "ere"."""
    p = project("They was late.")
    assert source_edits(p, Edit(5, 8, "were")) == [Edit(5, 8, "were")]


def test_checker_sees_through_formatting(checker):
    text = "The **list** of items *are* on the desk.\n\n- [They was](http://x.org) late."
    findings = {f.rule_id: f for f in checker.check(text)}
    assert text[findings["SVA001"].start : findings["SVA001"].end] in ("are", "was")
    fixed = text
    for f in sorted((f for f in checker.check(text) if f.rule_id.startswith("SVA")), key=lambda f: -f.start):
        fixed = apply_edits(fixed, f.edits)
    assert fixed == "The **list** of items *is* on the desk.\n\n- [They were](http://x.org) late."


def test_evidence_points_at_source_characters(checker):
    text = "The **list** of `items` are on the desk."
    [f] = [f for f in checker.check(text) if f.rule_id == "SVA001"]
    for e in f.evidence:
        assert text[e.start : e.end] == e.text
        if e.head is not None:
            assert text[e.head_start : e.head_end] == e.head


def test_unchanged_blocks_are_not_parsed_again(checker, monkeypatch):
    text = "First paragraph is fine.\n\nThey was late."
    checker.check(text)
    parsed = []
    original = checker.nlp.pipe
    monkeypatch.setattr(checker.nlp, "pipe", lambda texts, **k: original(parsed.extend(t := list(texts)) or t, **k))
    checker.check(text + "\n\nA new paragraph.")
    assert parsed == ["A new paragraph."]
