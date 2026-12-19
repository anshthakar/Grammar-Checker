"""The quality signals: scoring, thresholds, spans and edits."""
import subprocess
import sys

import pytest

from grammar_checker import Checker, apply_edits, cli

pytest.importorskip("torch", reason="needs the optional quality dependencies")

from grammar_checker import quality  # noqa: E402
from grammar_checker.quality.phrases import PATTERN, WORDY, shorten  # noqa: E402


@pytest.fixture(scope="module")
def checker():
    return quality.QualityChecker()


def ids(findings):
    return {f.rule_id for f in findings}


# --- The model's scores ----------------------------------------------------

def test_scores_cover_every_word(checker):
    text = "Café owners — all of them — won’t  open today 🌳 (really)."
    words = checker.lm.score(text)
    assert [text[w.start : w.end] for w in words] == [
        "Café", "owners", "all", "of", "them", "won’t", "open", "today", "🌳", "(really).",
    ]


def test_context_changes_scores_but_not_offsets(checker):
    alone = checker.lm.score("It sank.")
    after = checker.lm.score("It sank.", "The ship hit an iceberg.")
    assert [(w.start, w.end) for w in alone] == [(w.start, w.end) for w in after]
    assert after[1].bits < alone[1].bits


def test_fluent_order_scores_lower(checker):
    def total(text):
        return sum(w.bits for w in checker.lm.score(text))
    assert total("She has lived here for ten years.") < total("She has here lived ten for years.")


def test_very_long_text_is_truncated_not_crashed(checker):
    assert 0 < len(checker.lm.score("word " * 3000)) < 3000


def test_scores_are_repeatable(checker):
    text = "The answer should not change between runs."
    first = checker.lm.score(text)
    checker.lm._cache.clear()
    assert checker.lm.score(text) == first


# --- Awkward phrasing ------------------------------------------------------

# Real learner sentences from the JFLEG validation split (the test split is kept for measurement).
# The model reads left to right, so it notices a slip at the word after it: spans cover both.
@pytest.mark.parametrize("sentence, word", [
    ("There are several reason.", "reason"),
    ("There are many people that don't think before take a choose.", "choose"),
    ("This creates people to pier pressure.", "pier"),
    ("Last one is they have to study about disease which means that will be save.", "save"),
])
def test_flags_awkward_phrasing_at_the_span(checker, sentence, word):
    spans = [sentence[f.start : f.end] for f in checker.check(sentence) if f.rule_id == "AWK001"]
    assert any(word in s for s in spans), spans


@pytest.mark.parametrize("sentence", [
    "There are several reasons.",
    "Many people don't think before making a choice.",
    "This puts people under peer pressure.",
    "She has been living here for ten years and she likes it.",
    "The mitochondria produce most of the energy that a cell needs.",
    "Priya Raghunathan moved from Chennai to Reykjavik in 2019.",
])
def test_ignores_fluent_and_technical_text(checker, sentence):
    assert "AWK001" not in ids(checker.check(sentence))


# --- Wordiness -------------------------------------------------------------

@pytest.mark.parametrize("before, after", [
    ("We left early in order to catch the last train home.", "We left early to catch the last train home."),
    ("Due to the fact that it rained, the game was cancelled.", "Because it rained, the game was cancelled."),
    ("It is important to note that the results may vary.", "The results may vary."),
    ("The trip was an unexpected surprise for the whole family.", "The trip was a surprise for the whole family."),
    ("She goes running on a daily basis before work.", "She goes running daily before work."),
])
def test_wordy_phrases_are_shortened(checker, before, after):
    [finding] = [f for f in checker.check(before) if f.rule_id == "WRD001"]
    assert apply_edits(before, finding.edits) == after
    assert [e.kind for e in finding.evidence] == ["lexicon", "score", "score"]


@pytest.mark.parametrize("phrase", WORDY)
def test_every_listed_phrase_matches_and_shortens(phrase):
    text = f"Then {phrase} some words follow."
    match = PATTERN.search(text)
    assert match and match.group().lower() == phrase
    start, end, new = shorten(text, match)
    result = text[:start] + new + text[end:]
    assert len(result) < len(text) and "  " not in result


def test_phrase_split_across_lines_keeps_offsets(checker):
    text = "# Title\n\nWe left early in order\nto catch the last train home."
    [finding] = [f for f in checker.check(text) if f.rule_id == "WRD001"]
    assert text[finding.start : finding.end] == "in order\nto"


# --- Dense sentences -------------------------------------------------------

def test_dense_sentence(checker):
    dense = (
        "Notwithstanding earlier objections from regional auditors, the committee's revised procurement "
        "framework, drafted hastily over several weekends, obliges suppliers to disclose subcontractor "
        "margins, warehouse emissions, dormant liabilities, and pending arbitration, while exempting "
        "cooperatives, charities, municipal laboratories, and any vendor whose turnover, averaged across "
        "four fiscal quarters, falls beneath thresholds that ministers may quietly amend."
    )
    assert "CLR001" in ids(checker.check(dense))
    assert "CLR001" not in ids(checker.check("The committee met on Monday. It agreed on a new plan."))


# --- Traceability and separation -------------------------------------------

def test_every_finding_shows_the_numbers_behind_it(checker):
    for f in checker.check("There are several reason. We left early in order to catch the last train home."):
        assert f.severity == "suggestion"
        assert any(e.kind == "score" and "bits" in e.relation for e in f.evidence)


def test_scores_shown_exceed_the_limit_shown(checker):
    limit = quality.threshold("word_excess", quality.AWKWARD_PERCENTILE)
    found = [f for f in checker.check("There are several reason.") if f.rule_id == "AWK001"]
    assert found
    for f in found:
        assert float(f.evidence[-1].relation.removesuffix(" bits")) >= round(limit, 1)


def test_calibration_belongs_to_the_configured_model():
    data = quality.calibration()
    assert (data["model"], data["revision"]) == (quality.LM_NAME, quality.LM_REVISION)


def test_grammar_error_hides_the_awkward_flag_for_the_same_words(checker):
    text = "There are several reason."
    awkward = [f for f in checker.check(text) if f.rule_id == "AWK001"]
    error = Checker(checker.nlp).check("They was late.")[0]
    covering = type(error)(**{**error.__dict__, "start": 0, "end": len(text)})
    assert awkward and quality.merge([covering], awkward) == [covering]


def test_rules_do_not_load_the_language_model():
    # (spaCy itself imports torch when it is installed, so torch proves nothing.)
    code = "import sys, grammar_checker.cli as c; c.main(['--text', 'Fine.']); " \
           "sys.exit('transformers' in sys.modules or 'grammar_checker.quality' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code]).returncode == 0


@pytest.mark.parametrize("text", ["", " ", "\n\n", ".", "🌳", "a", "- "])
def test_degenerate_input_is_quiet(checker, text):
    assert checker.check(text) == []


def test_cli_quality_flag(capsys):
    text = "We left early in order to catch the last train home."
    assert cli.main(["--text", text]) == 0
    assert "WRD001" not in capsys.readouterr().out
    assert cli.main(["--quality", "--text", text]) == 0
    assert "WRD001" in capsys.readouterr().out
    assert cli.main(["--quality", "--disable", "WRD001", "--text", text]) == 0
    assert "WRD001" not in capsys.readouterr().out
