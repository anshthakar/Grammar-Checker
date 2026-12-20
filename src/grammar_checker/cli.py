"""Command line: grammar-check FILE, grammar-check --text "...", or pipe to stdin."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .engine import DEFAULT_MODEL, Checker
from .models import Finding, Severity
from .rules import RULES


# Spelled out here so that --disable can be checked without importing the model code.
QUALITY_IDS = ("AWK001", "WRD001", "CLR001")


def render(text: str, f: Finding, title: str) -> str:
    line = text.count("\n", 0, f.start) + 1
    column = f.start - text.rfind("\n", 0, f.start)
    return "\n".join([
        f"{line}:{column}  {f.severity}  {f.rule_id}  {title}",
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
    p.add_argument("--quality", action="store_true",
                   help="also score phrasing with a local language model (slower; needs the quality extra)")
    p.add_argument("--model", default=DEFAULT_MODEL, help=f"spaCy model (default {DEFAULT_MODEL})")
    p.add_argument("--rules", action="store_true", help="list the grammar rules and exit")
    p.add_argument("--serve", action="store_true", help="open the editor in your browser")
    p.add_argument("--port", type=int, default=8765, help="port for --serve (default 8765)")
    p.add_argument("--no-browser", action="store_true", help="with --serve, don't open a browser")
    args = p.parse_args(argv)

    if args.rules:
        for r in RULES.values():
            print(f"{r.id}  {r.severity:<10}  {r.title}\n        {r.pattern}")
        return 0
    if args.serve:
        from .web import serve
        try:
            serve(args.model, args.port, open_browser=not args.no_browser)
        except OSError as e:
            print(f"Can't start the editor on port {args.port}: {e}. Try another port with --port.", file=sys.stderr)
            return 2
        return 0
    if unknown := [r for r in args.disable if r not in RULES and r not in QUALITY_IDS]:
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

    titles = {r.id: r.title for r in RULES.values()}
    try:
        checker = Checker(args.model, [r for r in args.disable if r in RULES])
    except OSError as e:
        print(f"Can't load the spaCy model: {e}", file=sys.stderr)
        return 2
    findings = checker.check(text)
    if args.quality:
        try:
            from . import quality
        except ModuleNotFoundError as e:
            print(f"--quality needs extra packages ({e.name} is missing). Run: uv sync --extra quality", file=sys.stderr)
            return 2
        try:
            scorer = quality.QualityChecker(checker.nlp)
        except OSError as e:
            print(f"Can't load the language model (it is downloaded on first use): {e}", file=sys.stderr)
            return 2
        titles |= {r.id: r.title for r in quality.SIGNALS.values()}
        scored = [f for f in scorer.check(text) if f.rule_id not in args.disable]
        findings = quality.merge(findings, scored)
    if args.json:
        print(json.dumps([f.to_dict() for f in findings], ensure_ascii=False, indent=2))
    elif findings:
        print("\n\n".join(render(text, f, titles[f.rule_id]) for f in findings))
    else:
        print("No issues found.")
    return 1 if any(f.severity is Severity.ERROR for f in findings) else 0


if __name__ == "__main__":
    sys.exit(main())
