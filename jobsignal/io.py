"""Read postings from JSON Lines, a JSON list, CSV, or a folder of .txt/.md files."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from .extract import Posting

_FIELDS = {"id": ("id", "job_id", "url"), "title": ("title", "job_title", "position"),
           "company": ("company", "company_name", "employer"), "location": ("location", "locations"),
           "text": ("text", "description", "body", "content")}


def _pick(rec: dict, key: str) -> str:
    for k in _FIELDS[key]:
        if rec.get(k) not in (None, ""):
            v = rec[k]
            return ", ".join(v) if isinstance(v, list) else str(v)
    return ""


def _from_record(rec: dict, fallback_id: str) -> Posting:
    title = _pick(rec, "title")
    if not title:
        raise ValueError(f"posting {fallback_id} has no title")
    return Posting(id=_pick(rec, "id") or fallback_id, title=title, company=_pick(rec, "company"),
                   location=_pick(rec, "location"), text=_pick(rec, "text"))


def _from_text_file(path: Path) -> Posting:
    """First line is the title; optional 'Company:' and 'Location:' lines follow."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or not lines[0].strip():
        raise ValueError(f"{path} is empty or has no title line")
    title = lines[0].lstrip("# ").strip()
    meta = {"company": "", "location": ""}
    body_start = 1
    for i, line in enumerate(lines[1:6], start=1):
        key, _, value = line.partition(":")
        if key.strip().lower() in meta and value.strip():
            meta[key.strip().lower()] = value.strip()
            body_start = i + 1
    return Posting(id=path.stem, title=title, company=meta["company"], location=meta["location"],
                   text="\n".join(lines[body_start:]).strip())


def load(path: str | Path) -> list[Posting]:
    path = Path(path)
    if path.is_dir():
        files = sorted(p for p in path.iterdir() if p.suffix.lower() in (".txt", ".md"))
        return [_from_text_file(p) for p in files]
    raw = path.read_text(encoding="utf-8")
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return [_from_record(r, f"row{i}") for i, r in enumerate(csv.DictReader(raw.splitlines()), 1)]
    if suffix in (".jsonl", ".ndjson"):
        recs = [json.loads(l) for l in raw.splitlines() if l.strip()]
    elif suffix == ".json":
        recs = json.loads(raw)
        if isinstance(recs, dict):
            recs = recs.get("postings") or recs.get("jobs") or [recs]
    else:
        return [_from_text_file(path)]
    postings = [_from_record(r, f"post{i}") for i, r in enumerate(recs, 1)]
    ids = [p.id for p in postings]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate posting ids in input")
    return postings
