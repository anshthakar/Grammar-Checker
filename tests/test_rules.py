"""Does each rule fire when it should, stay quiet when it should, and say why?"""
import pytest
from cases import BAD, GOOD

from grammar_checker import apply_edits
from grammar_checker.rules import RULES

# Both models read "the phone rang" here as a compound noun, so there is no
# subject to compare against. Strict: if a model upgrade fixes it, we'll know.
PARSER_MISSES = {"While watching the movie, the phone rang."}


def _bad():
    for rule, sentences in BAD.items():
        for s in sentences:
            marks = [pytest.mark.xfail(strict=True, reason="misparsed")] if s in PARSER_MISSES else []
            yield pytest.param(rule, s, marks=marks, id=f"{rule}-{s}")


def _good():
    return [pytest.param(prefix, s, id=f"{prefix}-{s}") for prefix, ss in GOOD.items() for s in ss]


def test_every_rule_has_known_bad_cases():
    assert BAD.keys() == RULES.keys()


@pytest.mark.parametrize("rule, sentence", list(_bad()))
def test_flags_known_bad(checker, rule, sentence):
    assert rule in {f.rule_id for f in checker.check(sentence)}


@pytest.mark.parametrize("prefix, sentence", _good())
def test_ignores_known_good(checker, prefix, sentence):
    assert [f.message for f in checker.check(sentence) if f.rule_id.startswith(prefix)] == []


# --- Explanations ----------------------------------------------------------

@pytest.mark.parametrize("sentence, rule, relations", [
    ("The list of items are on the desk.", "SVA001", {("list", "nsubj", "are"), ("items", "pobj", "of")}),
    ("There is many reasons to stay.", "SVA003", {("There", "expl", "is"), ("reasons", "attr", "is")}),
    ("I admire people who works hard.", "SVA005", {("who", "nsubj", "works"), ("works", "relcl", "people")}),
    ("Walking down the street, the trees looked beautiful.", "MOD001",
     {("Walking", "advcl", "looked"), ("trees", "nsubj", "looked")}),
    ("After reading the book, the movie was disappointing.", "MOD002",
     {("After", "prep", "was"), ("reading", "pcomp", "After")}),
    ("He only ate three apples.", "MOD004", {("only", "advmod", "ate"), ("apples", "dobj", "ate")}),
    ("The ball was thrown by John.", "PAS001",
     {("ball", "nsubjpass", "thrown"), ("was", "auxpass", "thrown"), ("by", "agent", "thrown"), ("John", "pobj", "by")}),
    ("Because the rain was falling.", "FRG001", {("Because", "mark", "falling")}),
    ("The man who lives next door.", "FRG003", {("lives", "relcl", "man")}),
])
def test_evidence_names_the_relations(checker, sentence, rule, relations):
    finding = next(f for f in checker.check(sentence) if f.rule_id == rule)
    assert relations <= {(e.text, e.relation, e.head) for e in finding.evidence if e.kind == "arc"}


def test_word_list_use_is_disclosed(checker):
    finding = next(f for f in checker.check("Walking down the street, the trees looked beautiful.")
                   if f.rule_id == "MOD001")
    assert {e.relation for e in finding.evidence if e.kind == "lexicon"} == {"sentient verbs", "WordNet animacy"}


# --- Corrections -----------------------------------------------------------

@pytest.mark.parametrize("before, after", [
    ("The list of items are on the desk.", "The list of items is on the desk."),
    ("She don't like the idea.", "She doesn't like the idea."),
    ("He have a new car.", "He has a new car."),
    ("They was late for the meeting.", "They were late for the meeting."),
    ("I is ready to go.", "I am ready to go."),
    ("Does the children like music?", "Do the children like music?"),
    ("My brother carry the bags.", "My brother carries the bags."),
    ("The students has finished the test.", "The students have finished the test."),
    ("There is many reasons to stay.", "There are many reasons to stay."),
    ("He only ate three apples.", "He ate only three apples."),
])
def test_edits_fix_the_sentence(checker, before, after):
    edits = [e for f in checker.check(before) if f.edits for e in f.edits]
    assert apply_edits(before, edits) == after


@pytest.mark.parametrize("sentence", [s for k in BAD if k.startswith("SVA") for s in BAD[k]])
def test_corrected_agreement_is_accepted(checker, sentence):
    for f in checker.check(sentence):
        if f.rule_id.startswith("SVA"):
            fixed = apply_edits(sentence, f.edits)
            assert not [g for g in checker.check(fixed) if g.rule_id.startswith("SVA")], fixed


def test_severities(checker):
    """Passive voice is a style note, never an error."""
    by_rule = {f.rule_id: f.severity for f in checker.check("Mistakes were made. They was late.")}
    assert by_rule == {"PAS002": "suggestion", "SVA001": "error"}


def test_spoken_contraction_is_only_a_suggestion(checker):
    findings = [f for f in checker.check("There's many reasons to stay.") if f.rule_id == "SVA003"]
    assert [f.severity for f in findings] == ["suggestion"]
