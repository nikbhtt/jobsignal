"""Skill-demand report across many extracted postings."""
from __future__ import annotations

import csv
import io
import json
from collections import Counter
from itertools import combinations
from statistics import median

from .extract import Extracted
from .taxonomy import Taxonomy


def _annual(r: Extracted) -> bool:
    """Hourly contract rates are not comparable with salaries, so medians leave them out."""
    return r.salary is not None and r.salary.period != "hour"


def demand(rows: list[Extracted], taxonomy: Taxonomy) -> list[dict]:
    n = len(rows) or 1
    req, nice, pay = Counter(), Counter(), {}
    for r in rows:
        for s in r.skills_required:
            req[s] += 1
        for s in r.skills_nice:
            nice[s] += 1
        if _annual(r):
            mid = (r.salary.annual_inr_low + r.salary.annual_inr_high) / 2
            for s in set(r.skills_required) | set(r.skills_nice):
                pay.setdefault(s, []).append(mid)
    out = []
    for s in set(req) | set(nice):
        total = req[s] + nice[s]
        out.append({
            "skill": s, "category": taxonomy.category(s), "postings": total,
            "share": round(total / n, 3), "required": req[s], "nice_to_have": nice[s],
            "salaried_postings": len(pay.get(s, [])),
            "median_mid_salary_inr": round(median(pay[s])) if s in pay else None,
        })
    out.sort(key=lambda d: (-d["postings"], -d["required"], d["skill"].lower()))
    return out


def pairs(rows: list[Extracted], top: int = 10, min_count: int = 2) -> list[tuple[str, str, int]]:
    c = Counter()
    for r in rows:
        skills = sorted(set(r.skills_required) | set(r.skills_nice), key=str.lower)
        c.update(combinations(skills, 2))
    return [(a, b, k) for (a, b), k in c.most_common() if k >= min_count][:top]


def summary(rows: list[Extracted]) -> dict:
    sal = [r for r in rows if _annual(r)]
    return {
        "postings": len(rows),
        "seniority": dict(Counter(r.seniority for r in rows).most_common()),
        "remote": dict(Counter(r.remote for r in rows).most_common()),
        "remote_open_to_india": sum(1 for r in rows if r.remote == "remote" and
                                    ("India" in r.remote_regions or "Anywhere" in r.remote_regions)),
        "with_salary": len(sal),
        "hourly_rates": sum(1 for r in rows if r.salary and r.salary.period == "hour"),
        "median_mid_salary_inr": round(median((r.salary.annual_inr_low + r.salary.annual_inr_high) / 2 for r in sal)) if sal else None,
    }


def _lpa(v):
    return "-" if v is None else f"{v / 100_000:.1f} LPA"


def markdown(rows: list[Extracted], taxonomy: Taxonomy, top: int = 15) -> str:
    s = summary(rows)
    lines = ["# Skill demand report", "",
             f"{s['postings']} postings. Remote: {s['remote']}. Remote and open to India: {s['remote_open_to_india']}. "
             f"Annual salary stated in {s['with_salary']} (median midpoint {_lpa(s['median_mid_salary_inr'])}); "
             f"hourly rates left out of medians: {s['hourly_rates']}.", "",
             f"Seniority: {s['seniority']}", "",
             "| Skill | Category | Postings | Share | Required | Nice to have | Median mid salary |",
             "|---|---|---|---|---|---|---|"]
    for d in demand(rows, taxonomy)[:top]:
        lines.append(f"| {d['skill']} | {d['category']} | {d['postings']} | {d['share']:.0%} | {d['required']} | "
                     f"{d['nice_to_have']} | {_lpa(d['median_mid_salary_inr'])} ({d['salaried_postings']}) |")
    p = pairs(rows)
    if p:
        lines += ["", "## Skills that appear together", ""] + [f"- {a} + {b}: {k}" for a, b, k in p]
    return "\n".join(lines) + "\n"


def postings_csv(rows: list[Extracted]) -> str:
    buf = io.StringIO()
    dicts = [r.row() for r in rows]
    if not dicts:
        return ""
    w = csv.DictWriter(buf, fieldnames=list(dicts[0].keys()), lineterminator="\n")
    w.writeheader()
    w.writerows(dicts)
    return buf.getvalue()


def demand_csv(rows: list[Extracted], taxonomy: Taxonomy) -> str:
    buf = io.StringIO()
    d = demand(rows, taxonomy)
    w = csv.DictWriter(buf, fieldnames=["skill", "category", "postings", "share", "required", "nice_to_have",
                                        "salaried_postings", "median_mid_salary_inr"], lineterminator="\n")
    w.writeheader()
    w.writerows(d)
    return buf.getvalue()


def as_json(rows: list[Extracted], taxonomy: Taxonomy) -> str:
    return json.dumps({"summary": summary(rows), "demand": demand(rows, taxonomy),
                       "pairs": pairs(rows), "postings": [r.row() for r in rows]}, indent=2)
