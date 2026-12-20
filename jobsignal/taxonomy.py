"""Skill taxonomy: canonical names, categories and the phrases that mean them.

Each alias is matched as a whole phrase, case-insensitive, unless the skill is
marked ``case_sensitive`` (used for short names like "Go" and "R" that are also
ordinary words).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Skill:
    name: str
    category: str
    aliases: list[str] = field(default_factory=list)
    case_sensitive: bool = False
    patterns: list[re.Pattern] = field(default_factory=list, repr=False)


def _compile(alias: str, case_sensitive: bool) -> re.Pattern:
    # Word-ish boundaries that also work for names like "C++", "C#", ".NET" and "Node.js".
    body = re.escape(alias).replace(r"\ ", r"[\s\-]+")
    flags = 0 if case_sensitive else re.IGNORECASE
    return re.compile(r"(?<![\w+#.&])" + body + r"(?![\w+#&]|\.\w)", flags)


class Taxonomy:
    def __init__(self, skills: list[Skill]):
        names = [s.name.lower() for s in skills]
        dupes = {n for n in names if names.count(n) > 1}
        if dupes:
            raise ValueError(f"duplicate skill names in taxonomy: {sorted(dupes)}")
        self.skills = skills
        for s in skills:
            s.patterns = [_compile(a, s.case_sensitive) for a in [s.name, *s.aliases]]

    @classmethod
    def from_yaml(cls, path: str | Path) -> "Taxonomy":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        skills = []
        for category, entries in data.items():
            for e in entries or []:
                if isinstance(e, str):
                    e = {"name": e}
                skills.append(Skill(name=e["name"], category=category,
                                    aliases=list(e.get("aliases", [])),
                                    case_sensitive=bool(e.get("case_sensitive", False))))
        return cls(skills)

    @classmethod
    def default(cls) -> "Taxonomy":
        return cls.from_yaml(Path(__file__).with_name("skills.yaml"))

    def find(self, text: str) -> dict[str, list[int]]:
        """Return {skill name: [character offsets]} for every skill found in text."""
        found: dict[str, list[int]] = {}
        for s in self.skills:
            hits = sorted({m.start() for p in s.patterns for m in p.finditer(text)})
            if hits:
                found[s.name] = hits
        return found

    def category(self, name: str) -> str:
        for s in self.skills:
            if s.name == name:
                return s.category
        raise KeyError(name)
