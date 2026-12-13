"""Command line: grammar-check FILE, grammar-check --text "...", or pipe to stdin."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .engine import DEFAULT_MODEL, Checker
from .models import Finding, Severity
from .rules import RULES


def render(text: str, f: Finding) -> str:
    line = text.count("\n", 0, f.start) + 1
    column = f.start - text.rfind("\n", 0, f.start)
    return "\n".join([
        f"{line}:{column}  {f.severity}  {f.rule_id}  {RULES[f.rule_id].title}",
        f"  “{' '.join(text[f.start:f.end].split())}”",
        f"  {f.message}",
        "  Why:",
        *(f"    {e}" for e in f.evidence),
    ])


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(
        prog="grammar-check",
        description="Explainable, rule-based grammar checks.",
        epilog="Exit status: 0 no errors (there may be warnings), 1 errors found, 2 could not run.",
    )
    p.add_argument("file", nargs="?", help="file to check; omit it or use - for stdin")
    p.add_argument("--text", help="check this text instead of a file")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--disable", action="append", default=[], metavar="RULE", help="turn a rule off (repeatable)")
    p.add_argument("--model", default=DEFAULT_MODEL, help=f"spaCy model (default {DEFAULT_MODEL})")
    p.add_argument("--rules", action="store_true", help="list the rules and exit")
    args = p.parse_args(argv)

    if args.rules:
        for r in RULES.values():
            print(f"{r.id}  {r.severity:<10}  {r.title}\n        {r.pattern}")
        return 0
    if unknown := [r for r in args.disable if r not in RULES]:
        p.error(f"unknown rule: {', '.join(unknown)} (see --rules)")
    try:
        if args.text is not None:
            text = args.text
        elif args.file and args.file != "-":
            text = Path(args.file).read_bytes().decode("utf-8-sig")
        else:
            text = sys.stdin.buffer.read().decode("utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        print(f"Can't read the input: {e}", file=sys.stderr)
        return 2

    findings = Checker(args.model, args.disable).check(text)
    if args.json:
        print(json.dumps([f.to_dict() for f in findings], ensure_ascii=False, indent=2))
    elif findings:
        print("\n\n".join(render(text, f) for f in findings))
    else:
        print("No issues found.")
    return 1 if any(f.severity is Severity.ERROR for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
