"""Command line: jobsignal extract | report."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import report
from .extract import extract
from .io import load
from .taxonomy import Taxonomy


def _common(p: argparse.ArgumentParser) -> None:
    p.add_argument("input", help="postings file (.jsonl, .json, .csv, .txt) or a folder of .txt/.md")
    p.add_argument("--skills", help="custom skills.yaml (default: built-in taxonomy)")
    p.add_argument("--usd-to-inr", type=float, default=85.0, help="exchange rate for USD salaries (default 85)")
    p.add_argument("-o", "--output", help="write to this file instead of stdout")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="jobsignal", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract", help="one row per posting: skills, seniority, salary, remote policy")
    _common(e)
    r = sub.add_parser("report", help="skill demand across postings")
    _common(r)
    r.add_argument("--format", choices=["md", "csv", "json"], default="md")
    r.add_argument("--top", type=int, default=15)
    a = ap.parse_args(argv)
    try:
        tax = Taxonomy.from_yaml(a.skills) if a.skills else Taxonomy.default()
        rows = [extract(p, tax, usd_to_inr=a.usd_to_inr) for p in load(a.input)]
    except (OSError, ValueError) as exc:
        print(f"jobsignal: {exc}", file=sys.stderr)
        return 2
    if a.cmd == "extract":
        out = report.postings_csv(rows)
    elif a.format == "csv":
        out = report.demand_csv(rows, tax)
    elif a.format == "json":
        out = report.as_json(rows, tax)
    else:
        out = report.markdown(rows, tax, top=a.top)
    if a.output:
        Path(a.output).write_text(out, encoding="utf-8")
    else:
        sys.stdout.write(out)
    return 0
