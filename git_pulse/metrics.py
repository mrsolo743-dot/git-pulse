"""Метрики по истории коммитов: авторы, активность, горячие точки, связанность, bus factor."""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from itertools import combinations
from typing import Dict, Iterable, List, Optional, Sequence

from .gitlog import Commit

WEEKDAYS_RU = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]
ROOT = "."


def _day(c: Commit) -> date:
    return c.local_dt.date()


def _iso(ts: int) -> str:
    return datetime.fromtimestamp(ts, timezone.utc).date().isoformat()


def summary(commits: Sequence[Commit]) -> Dict[str, object]:
    if not commits:
        return {"commits": 0, "authors": 0, "files": 0, "added": 0, "deleted": 0,
                "first": None, "last": None, "span_days": 0, "active_days": 0,
                "commits_per_week": 0.0, "busiest_weekday": None, "busiest_hour": None,
                "top_author": None}
    days = {_day(c) for c in commits}
    first, last = commits[0], commits[-1]
    span = (_day(last) - _day(first)).days + 1
    weekday = Counter(c.local_dt.weekday() for c in commits).most_common(1)[0][0]
    hour = Counter(c.local_dt.hour for c in commits).most_common(1)[0][0]
    authors = Counter(c.author for c in commits)
    return {
        "commits": len(commits),
        "authors": len(authors),
        "files": len({f.path for c in commits for f in c.files}),
        "added": sum(c.added for c in commits),
        "deleted": sum(c.deleted for c in commits),
        "first": _day(first).isoformat(),
        "last": _day(last).isoformat(),
        "span_days": span,
        "active_days": len(days),
        "commits_per_week": round(len(commits) / max(span / 7, 1), 2),
        "busiest_weekday": WEEKDAYS_RU[weekday],
        "busiest_hour": hour,
        "top_author": sorted(authors.items(), key=lambda kv: (-kv[1], kv[0]))[0][0],
    }


def author_stats(commits: Sequence[Commit]) -> List[Dict[str, object]]:
    data: Dict[str, Dict[str, object]] = {}
    total = len(commits) or 1
    for c in commits:
        a = data.setdefault(c.author, {
            "author": c.author, "emails": set(), "commits": 0, "added": 0, "deleted": 0,
            "files": set(), "days": set(), "first": _day(c), "last": _day(c),
        })
        a["emails"].add(c.email)
        a["commits"] += 1
        a["added"] += c.added
        a["deleted"] += c.deleted
        a["files"].update(f.path for f in c.files)
        a["days"].add(_day(c))
        a["first"] = min(a["first"], _day(c))
        a["last"] = max(a["last"], _day(c))
    rows = []
    for a in data.values():
        rows.append({
            "author": a["author"],
            "emails": sorted(a["emails"]),
            "commits": a["commits"],
            "share": round(100 * a["commits"] / total, 1),
            "added": a["added"],
            "deleted": a["deleted"],
            "files": len(a["files"]),
            "active_days": len(a["days"]),
            "first": a["first"].isoformat(),
            "last": a["last"].isoformat(),
        })
    rows.sort(key=lambda r: (-r["commits"], r["author"]))
    return rows


def heatmap(commits: Iterable[Commit]) -> List[List[int]]:
    """Матрица 7×24: день недели (Пн=0) × час в локальном времени автора."""
    grid = [[0] * 24 for _ in range(7)]
    for c in commits:
        dt = c.local_dt
        grid[dt.weekday()][dt.hour] += 1
    return grid


def timeline(commits: Sequence[Commit], period: str = "week") -> List[Dict[str, object]]:
    """Активность по неделям (понедельник) или месяцам, с пустыми периодами."""
    if period not in ("week", "month"):
        raise ValueError("period должен быть 'week' или 'month'")
    if not commits:
        return []

    def bucket(d: date) -> date:
        if period == "week":
            return d - timedelta(days=d.weekday())
        return d.replace(day=1)

    def step(d: date) -> date:
        if period == "week":
            return d + timedelta(days=7)
        return (d.replace(day=28) + timedelta(days=4)).replace(day=1)

    acc: Dict[date, Dict[str, object]] = {}
    for c in commits:
        b = bucket(_day(c))
        r = acc.setdefault(b, {"commits": 0, "added": 0, "deleted": 0, "authors": set()})
        r["commits"] += 1
        r["added"] += c.added
        r["deleted"] += c.deleted
        r["authors"].add(c.author)
    start, end = min(acc), max(acc)
    rows = []
    cur = start
    while cur <= end:
        r = acc.get(cur, {"commits": 0, "added": 0, "deleted": 0, "authors": set()})
        rows.append({"period": cur.isoformat(), "commits": r["commits"], "added": r["added"],
                     "deleted": r["deleted"], "authors": len(r["authors"])})
        cur = step(cur)
    return rows


def file_stats(commits: Sequence[Commit]) -> Dict[str, Dict[str, object]]:
    stats: Dict[str, Dict[str, object]] = {}
    for c in commits:
        for f in c.files:
            s = stats.setdefault(f.path, {
                "path": f.path, "revisions": 0, "added": 0, "deleted": 0,
                "author_churn": Counter(), "author_commits": Counter(),
                "first": c.timestamp, "last": c.timestamp, "last_author": c.author,
                "binary": False,
            })
            s["revisions"] += 1
            s["added"] += f.added
            s["deleted"] += f.deleted
            # бинарные файлы не дают строк — считаем каждое изменение за 1, чтобы был владелец
            s["author_churn"][c.author] += f.churn or 1
            s["author_commits"][c.author] += 1
            s["binary"] = s["binary"] or f.binary
            if c.timestamp >= s["last"]:
                s["last"], s["last_author"] = c.timestamp, c.author
            s["first"] = min(s["first"], c.timestamp)
    return stats


def owner_of(stat: Dict[str, object]):
    """Владелец файла — автор с наибольшим объёмом изменений (при равенстве — по имени)."""
    churn: Counter = stat["author_churn"]
    total = sum(churn.values()) or 1
    name, value = sorted(churn.items(), key=lambda kv: (-kv[1], kv[0]))[0]
    return name, round(100 * value / total, 1)


def _keep(path: str, existing: Optional[set]) -> bool:
    return existing is None or path in existing


def hotspots(commits: Sequence[Commit], top: int = 20, existing: Optional[set] = None) -> List[Dict[str, object]]:
    """Файлы, которые меняются чаще всего и сильнее всего.

    score = 0.5·ревизии + 0.3·log(churn) + 0.2·авторы, каждый компонент нормирован на максимум (0–100).
    """
    stats = [s for s in file_stats(commits).values() if _keep(s["path"], existing)]
    if not stats:
        return []
    max_rev = max(s["revisions"] for s in stats) or 1
    max_churn = max(math.log1p(s["added"] + s["deleted"]) for s in stats) or 1
    max_auth = max(len(s["author_churn"]) for s in stats) or 1
    rows = []
    for s in stats:
        churn = s["added"] + s["deleted"]
        n_auth = len(s["author_churn"])
        score = 100 * (0.5 * s["revisions"] / max_rev
                       + 0.3 * math.log1p(churn) / max_churn
                       + 0.2 * n_auth / max_auth)
        owner, share = owner_of(s)
        rows.append({
            "path": s["path"], "score": round(score, 1), "revisions": s["revisions"],
            "churn": churn, "added": s["added"], "deleted": s["deleted"], "authors": n_auth,
            "owner": owner, "owner_share": share, "last_change": _iso(s["last"]),
            "last_author": s["last_author"],
        })
    rows.sort(key=lambda r: (-r["score"], -r["revisions"], r["path"]))
    return rows[:top] if top else rows


def coupling(commits: Sequence[Commit], min_shared: int = 3, min_degree: float = 30.0,
             max_files: int = 30, top: int = 20, existing: Optional[set] = None) -> List[Dict[str, object]]:
    """Логическая связанность: пары файлов, которые часто меняются в одном коммите.

    degree = shared / среднее(ревизии A, ревизии B) · 100. Коммиты, где больше
    ``max_files`` файлов (массовые правки, форматирование), не учитываются.
    """
    revs: Counter = Counter()
    shared: Counter = Counter()
    for c in commits:
        paths = sorted({f.path for f in c.files if _keep(f.path, existing)})
        if not paths or len(paths) > max_files:
            continue
        revs.update(paths)
        shared.update(combinations(paths, 2))
    rows = []
    for (a, b), n in shared.items():
        if n < min_shared:
            continue
        degree = 100 * n / ((revs[a] + revs[b]) / 2)
        if degree < min_degree:
            continue
        rows.append({"a": a, "b": b, "shared": n, "revisions_a": revs[a],
                     "revisions_b": revs[b], "degree": round(degree, 1)})
    rows.sort(key=lambda r: (-r["degree"], -r["shared"], r["a"], r["b"]))
    return rows[:top] if top else rows


def directory_of(path: str, depth: int) -> str:
    parts = path.split("/")[:-1]
    if not parts or depth <= 0:
        return ROOT
    return "/".join(parts[:depth]) + "/"


def _bus_factor(owners: Counter, n_files: int, threshold: float) -> int:
    """Сколько главных владельцев должно уйти, чтобы более threshold файлов осталось без владельца."""
    covered = 0
    for k, (_, owned) in enumerate(sorted(owners.items(), key=lambda kv: (-kv[1], kv[0])), 1):
        covered += owned
        if covered > threshold * n_files:
            return k
    return len(owners)


def bus_factor(commits: Sequence[Commit], depth: int = 1, threshold: float = 0.5,
               existing: Optional[set] = None) -> List[Dict[str, object]]:
    """Bus factor по папкам заданной глубины и по проекту в целом (первая строка)."""
    if not 0 < threshold < 1:
        raise ValueError("threshold должен быть в интервале (0, 1)")
    stats = [s for s in file_stats(commits).values() if _keep(s["path"], existing)]
    groups: Dict[str, List[str]] = defaultdict(list)
    owner_by_file = {}
    for s in stats:
        owner_by_file[s["path"]] = owner_of(s)[0]
        groups[directory_of(s["path"], depth)].append(s["path"])
    rows = []

    def row(name: str, files: List[str]) -> Dict[str, object]:
        owners = Counter(owner_by_file[f] for f in files)
        authors = set()
        for s in stats:
            if s["path"] in files:
                authors.update(s["author_churn"])
        top_owner, top_cnt = sorted(owners.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        return {
            "directory": name, "files": len(files), "authors": len(authors),
            "bus_factor": _bus_factor(owners, len(files), threshold),
            "top_owner": top_owner, "top_owner_files": top_cnt,
            "top_owner_share": round(100 * top_cnt / len(files), 1),
            "owners": dict(sorted(owners.items(), key=lambda kv: (-kv[1], kv[0]))),
        }

    if stats:
        rows.append(row("(весь проект)", list(owner_by_file)))
        for name in sorted(groups):
            rows.append(row(name, groups[name]))
    return rows


def orphans(commits: Sequence[Commit], inactive_days: int = 180, now: Optional[date] = None,
            existing: Optional[set] = None) -> List[Dict[str, object]]:
    """Файлы, чей владелец не делал коммитов дольше ``inactive_days`` дней.

    «Сегодня» по умолчанию — дата последнего коммита, чтобы результат не зависел от дня запуска.
    """
    if not commits:
        return []
    if now is None:
        now = max(_day(c) for c in commits)
    last_seen: Dict[str, date] = {}
    for c in commits:
        last_seen[c.author] = max(last_seen.get(c.author, _day(c)), _day(c))
    rows = []
    for s in file_stats(commits).values():
        if not _keep(s["path"], existing):
            continue
        owner, share = owner_of(s)
        idle = (now - last_seen[owner]).days
        if idle > inactive_days:
            rows.append({"path": s["path"], "owner": owner, "owner_share": share,
                         "owner_last_commit": last_seen[owner].isoformat(), "idle_days": idle})
    rows.sort(key=lambda r: (-r["idle_days"], r["path"]))
    return rows
