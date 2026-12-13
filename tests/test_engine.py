"""Offsets, block splitting and the command line."""
import io
import json
import sys

import pytest

from grammar_checker import Checker, Finding, Severity, cli
from grammar_checker.engine import split_blocks

DOCUMENT = (
    "# Notes on the trees 🌳\r\n\r\n"
    "The list of items are\r\non the desk. “Café” is fine.\r\n\r\n"
    "- The dogs in the yard barks loudly.\r\n"
    "- a list item\r\n\r\n"
    "```\r\nthey was code\r\n```\r\n"
    "1. They was late for the meeting.\r\n"
)


def test_offsets_point_into_the_original_text(checker):
    findings = [f for f in checker.check(DOCUMENT) if f.rule_id == "SVA001"]
    assert [DOCUMENT[f.start : f.end] for f in findings] == ["are", "barks", "was"]
    for f in findings:
        for e in f.evidence:
            assert DOCUMENT[e.start : e.end] == e.text
            if e.head is not None:
                assert DOCUMENT[e.head_start : e.head_end] == e.head


def test_blocks_keep_their_length_and_position():
    for offset, block in split_blocks(DOCUMENT):
        original = DOCUMENT[offset : offset + len(block)]
        assert block == original.replace("\r", " ").replace("\n", " ")


@pytest.mark.parametrize("text, blocks", [
    ("", []),
    ("\n \n", []),
    ("One line", ["One line"]),
    ("A wrapped\nparagraph here.", ["A wrapped paragraph here."]),
    ("A Title\nThen a sentence.", ["A Title", "Then a sentence."]),
    ("# Heading\nthen text", ["Heading", "then text"]),
    ("- one\n- two", ["one", "two"]),
    ("1. one\n2. two", ["one", "two"]),
    ("> quoted text", ["quoted text"]),
    ("before\n```\ncode\n```\nafter", ["before", "after"]),
    ("Ends with a dash -\nnext", ["Ends with a dash - next"]),
])
def test_split_blocks(text, blocks):
    assert [b for _, b in split_blocks(text)] == blocks


@pytest.mark.parametrize("text", ["", "   ", "\n\n", ".", "?!", "#", "- ", "🌳", "```", "a", "''"])
def test_degenerate_input_is_quiet(checker, text):
    assert checker.check(text) == []


def test_disabled_rules_are_silent(checker):
    quiet = Checker(checker.nlp, disabled=["PAS002"])
    assert quiet.check("Mistakes were made.") == []
    with pytest.raises(ValueError, match="NOPE"):
        Checker(checker.nlp, disabled=["NOPE"])


def test_a_finding_without_evidence_cannot_exist():
    with pytest.raises(ValueError, match="without evidence"):
        Finding("SVA001", Severity.ERROR, 0, 1, "Trust me.", ())


# --- Command line ----------------------------------------------------------

SM = ["--model", "en_core_web_sm"]


def test_cli_explains_and_fails_on_errors(capsys):
    assert cli.main([*SM, "--text", "Fine.\nThe list of items are on the desk."]) == 1
    out = capsys.readouterr().out
    assert "2:19  error  SVA001" in out
    assert "list ─nsubj→ are" in out


def test_cli_suggestions_do_not_fail(capsys):
    assert cli.main([*SM, "--text", "Mistakes were made."]) == 0
    assert "PAS002" in capsys.readouterr().out


def test_cli_json_from_stdin(capsys, monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO("They was late.".encode())))
    assert cli.main([*SM, "--json"]) == 1
    [finding] = json.loads(capsys.readouterr().out)
    assert finding["rule_id"] == "SVA001"
    assert finding["edits"] == [{"start": 5, "end": 8, "replacement": "were"}]
    assert finding["evidence"][0]["relation"] == "nsubj"


def test_cli_missing_file(capsys):
    assert cli.main(["no-such-file.txt"]) == 2
    assert "Can't read" in capsys.readouterr().err


def test_cli_rejects_unknown_rule():
    with pytest.raises(SystemExit) as e:
        cli.main(["--disable", "NOPE", "--text", "x"])
    assert e.value.code == 2
