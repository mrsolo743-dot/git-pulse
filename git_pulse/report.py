"""Сборка отчёта и вывод в текст, JSON и автономный HTML."""

from __future__ import annotations

import json
import unicodedata
from datetime import datetime, timezone
from importlib import resources
from typing import Dict, List, Optional, Sequence

from . import __version__, metrics
from .gitlog import Commit

SECTIONS = ("summary", "authors", "heatmap", "timeline", "hotspots", "coupling", "busfactor", "orphans")


def build_report(commits: Sequence[Commit], *, repo_name: str = "repo", top: int = 20,
                 existing: Optional[set] = None, depth: int = 1, inactive_days: int = 180,
                 min_shared: int = 3, min_degree: float = 30.0, period: str = "week",
                 filters: Optional[dict] = None) -> Dict[str, object]:
    return {
        "meta": {
            "tool": "git-pulse", "version": __version__, "repo": repo_name,
            "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
            "filters": filters or {}, "period": period, "depth": depth,
            "inactive_days": inactive_days,
        },
        "summary": metrics.summary(commits),
        "authors": metrics.author_stats(commits),
        "heatmap": metrics.heatmap(commits),
        "timeline": metrics.timeline(commits, period),
        "hotspots": metrics.hotspots(commits, top=top, existing=existing),
        "coupling": metrics.coupling(commits, min_shared=min_shared, min_degree=min_degree,
                                     top=top, existing=existing),
        "busfactor": metrics.bus_factor(commits, depth=depth, existing=existing),
        "orphans": metrics.orphans(commits, inactive_days=inactive_days, existing=existing)[: top or None],
    }


# ---------- текст ----------

def _width(s: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in s)


def _pad(s: str, w: int, right: bool) -> str:
    gap = " " * max(w - _width(s), 0)
    return gap + s if right else s + gap


def table(headers: List[str], rows: List[List[object]], numeric: Optional[set] = None) -> str:
    numeric = numeric or set()
    cells = [[str(x) for x in r] for r in rows]
    widths = [_width(h) for h in headers]
    for r in cells:
        for i, x in enumerate(r):
            widths[i] = max(widths[i], _width(x))
    line = "  ".join(_pad(h, widths[i], i in numeric) for i, h in enumerate(headers))
    out = [line, "  ".join("─" * w for w in widths)]
    for r in cells:
        out.append("  ".join(_pad(x, widths[i], i in numeric) for i, x in enumerate(r)))
    return "\n".join(o.rstrip() for o in out)


def _bar(value: int, max_value: int, width: int = 24) -> str:
    if max_value <= 0:
        return ""
    n = round(width * value / max_value)
    return "█" * n


def text_summary(s: Dict[str, object]) -> str:
    if not s["commits"]:
        return "Коммитов не найдено (проверьте фильтры)."
    return "\n".join([
        f"Коммитов: {s['commits']}   авторов: {s['authors']}   файлов: {s['files']}",
        f"Строк: +{s['added']} / -{s['deleted']}",
        f"Период: {s['first']} — {s['last']} ({s['span_days']} дн., активных {s['active_days']})",
        f"В среднем {s['commits_per_week']} коммитов в неделю; чаще всего — {s['busiest_weekday']}, {s['busiest_hour']}:00",
        f"Самый активный автор: {s['top_author']}",
    ])


def text_authors(rows) -> str:
    return table(["Автор", "Коммиты", "%", "+строк", "-строк", "Файлы", "Дней", "Первый", "Последний"],
                 [[r["author"], r["commits"], r["share"], r["added"], r["deleted"], r["files"],
                   r["active_days"], r["first"], r["last"]] for r in rows],
                 numeric={1, 2, 3, 4, 5, 6})


def text_heatmap(grid) -> str:
    shades = "·░▒▓█"
    peak = max((v for row in grid for v in row), default=0)
    lines = ["    " + "".join(f"{h:<3d}"[:3] if h % 3 == 0 else "   " for h in range(24))]
    for d, row in enumerate(grid):
        cells = ""
        for v in row:
            idx = 0 if v == 0 or peak == 0 else 1 + min(3, int(4 * v / (peak + 1)))
            cells += (" ·" if idx == 0 else shades[idx] * 2) + " "
        lines.append(f"{metrics.WEEKDAYS_RU[d]}  {cells} {sum(row)}")
    lines.append(f"(максимум {peak} коммитов в ячейке; время — локальное время автора)")
    return "\n".join(lines)


def text_timeline(rows) -> str:
    peak = max((r["commits"] for r in rows), default=0)
    return "\n".join(f"{r['period']}  {r['commits']:>4}  {_bar(r['commits'], peak)}" for r in rows) or "Нет данных."


def text_hotspots(rows) -> str:
    if not rows:
        return "Нет данных."
    return table(["#", "Файл", "Оценка", "Ревизии", "Churn", "Авторы", "Владелец", "Доля %"],
                 [[i, r["path"], r["score"], r["revisions"], r["churn"], r["authors"], r["owner"],
                   r["owner_share"]] for i, r in enumerate(rows, 1)],
                 numeric={0, 2, 3, 4, 5, 7})


def text_coupling(rows) -> str:
    if not rows:
        return "Сильно связанных пар файлов не найдено."
    return table(["Файл A", "Файл B", "Вместе", "Связь %"],
                 [[r["a"], r["b"], r["shared"], r["degree"]] for r in rows], numeric={2, 3})


def text_busfactor(rows) -> str:
    if not rows:
        return "Нет данных."
    return table(["Папка", "Файлы", "Авторы", "Bus factor", "Главный владелец", "Его доля %"],
                 [[r["directory"], r["files"], r["authors"], r["bus_factor"], r["top_owner"],
                   r["top_owner_share"]] for r in rows], numeric={1, 2, 3, 5})


def text_orphans(rows) -> str:
    if not rows:
        return "«Осиротевших» файлов нет."
    return table(["Файл", "Владелец", "Доля %", "Последний коммит владельца", "Дней без активности"],
                 [[r["path"], r["owner"], r["owner_share"], r["owner_last_commit"], r["idle_days"]]
                  for r in rows], numeric={2, 4})


TEXT_RENDERERS = {
    "summary": ("Сводка", text_summary),
    "authors": ("Авторы", text_authors),
    "heatmap": ("Когда коммитят (день недели × час)", text_heatmap),
    "timeline": ("Активность по периодам", text_timeline),
    "hotspots": ("Горячие точки", text_hotspots),
    "coupling": ("Связанные файлы (меняются вместе)", text_coupling),
    "busfactor": ("Bus factor по папкам", text_busfactor),
    "orphans": ("«Осиротевшие» файлы", text_orphans),
}


def render_text(report: Dict[str, object], sections: Sequence[str] = SECTIONS) -> str:
    parts = [f"git-pulse {report['meta']['version']} — {report['meta']['repo']}"]
    for name in sections:
        title, fn = TEXT_RENDERERS[name]
        parts.append(f"\n== {title} ==\n{fn(report[name])}")
    return "\n".join(parts) + "\n"


def render_json(report: Dict[str, object], sections: Optional[Sequence[str]] = None) -> str:
    data = report if sections is None else {"meta": report["meta"], **{s: report[s] for s in sections}}
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def render_html(report: Dict[str, object]) -> str:
    template = resources.files("git_pulse").joinpath("assets/report.html").read_text(encoding="utf-8")
    payload = json.dumps(report, ensure_ascii=False)
    # защита от преждевременного закрытия <script> и HTML-комментариев внутри данных
    payload = payload.replace("</", "<\\/").replace("<!--", "<\\!--")
    title = str(report["meta"]["repo"]).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return template.replace("__TITLE__", title).replace("__DATA__", payload)
