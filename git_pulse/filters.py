"""Фильтры коммитов: даты, авторы, пути, merge-коммиты; объединение псевдонимов авторов."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import date
from fnmatch import fnmatch
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from .gitlog import Commit


def parse_date(value: Optional[str]) -> Optional[date]:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"некорректная дата {value!r}, нужен формат ГГГГ-ММ-ДД") from exc


def path_matches(path: str, pattern: str) -> bool:
    """Шаблон в стиле glob; шаблон, оканчивающийся на '/', означает папку целиком."""
    if pattern.endswith("/"):
        return path.startswith(pattern) or ("/" + pattern) in ("/" + path)
    return fnmatch(path, pattern) or fnmatch(path.rsplit("/", 1)[-1], pattern)


@dataclass
class Filters:
    since: Optional[date] = None
    until: Optional[date] = None
    authors: List[str] = field(default_factory=list)
    exclude_authors: List[str] = field(default_factory=list)
    include: List[str] = field(default_factory=list)
    exclude: List[str] = field(default_factory=list)
    include_merges: bool = False

    def describe(self) -> Dict[str, object]:
        return {
            "since": self.since.isoformat() if self.since else None,
            "until": self.until.isoformat() if self.until else None,
            "authors": self.authors,
            "exclude_authors": self.exclude_authors,
            "include": self.include,
            "exclude": self.exclude,
            "include_merges": self.include_merges,
        }

    def _author_ok(self, c: Commit) -> bool:
        who = f"{c.author} <{c.email}>".lower()
        if self.authors and not any(a.lower() in who for a in self.authors):
            return False
        if any(a.lower() in who for a in self.exclude_authors):
            return False
        return True

    def _path_ok(self, path: str) -> bool:
        if self.include and not any(path_matches(path, p) for p in self.include):
            return False
        if any(path_matches(path, p) for p in self.exclude):
            return False
        return True

    def apply(self, commits: Iterable[Commit]) -> List[Commit]:
        path_filtering = bool(self.include or self.exclude)
        out = []
        for c in commits:
            day = c.local_dt.date()
            if self.since and day < self.since:
                continue
            if self.until and day > self.until:
                continue
            if c.is_merge and not self.include_merges:
                continue
            if not self._author_ok(c):
                continue
            if path_filtering:
                files = tuple(f for f in c.files if self._path_ok(f.path))
                if not files:
                    continue
                c = replace(c, files=files)
            out.append(c)
        return out


def load_aliases(path: Path) -> Dict[str, str]:
    """Читает JSON вида {"Каноническое имя": ["email@old", "другое имя"]}.

    Возвращает словарь «псевдоним в нижнем регистре → каноническое имя».
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ValueError(f"файл псевдонимов не найден: {path}") from exc
    except json.JSONDecodeError as exc:
        raise ValueError(f"файл псевдонимов {path} — некорректный JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("файл псевдонимов должен содержать объект {имя: [псевдонимы]}")
    mapping: Dict[str, str] = {}
    for canonical, aliases in data.items():
        if isinstance(aliases, str):
            aliases = [aliases]
        if not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases):
            raise ValueError(f"псевдонимы для {canonical!r} должны быть списком строк")
        mapping[canonical.lower()] = canonical
        for a in aliases:
            mapping[a.strip().lower()] = canonical
    return mapping


def unify_authors(commits: Iterable[Commit], aliases: Optional[Dict[str, str]] = None) -> List[Commit]:
    """Сводит одного человека к одному имени.

    1) явные псевдонимы (по email или имени);
    2) одинаковый email → самое частое имя для этого email.
    """
    commits = list(commits)
    aliases = aliases or {}
    names_by_email: Dict[str, Counter] = defaultdict(Counter)
    for c in commits:
        names_by_email[c.email][c.author] += 1
    best_name = {email: cnt.most_common(1)[0][0] for email, cnt in names_by_email.items()}

    out = []
    for c in commits:
        name = aliases.get(c.email) or aliases.get(c.author.lower())
        if name is None:
            name = best_name.get(c.email, c.author)
            name = aliases.get(name.lower(), name)
        out.append(c if name == c.author else replace(c, author=name))
    return out
