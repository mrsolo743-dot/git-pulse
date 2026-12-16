"""Командная строка git-pulse."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .demo import generate_demo
from .filters import Filters, load_aliases, parse_date, unify_authors
from .gitlog import (GitError, ParseError, follow_renames, list_tracked_files, parse_log,
                     read_git_log)
from .report import build_report, render_html, render_json, render_text

ANALYSIS_COMMANDS = {
    "summary": "общая сводка",
    "authors": "статистика по авторам",
    "heatmap": "тепловая карта: день недели × час",
    "timeline": "активность по неделям или месяцам",
    "hotspots": "горячие точки — самые изменяемые файлы",
    "coupling": "файлы, которые меняются вместе",
    "busfactor": "bus factor и владельцы по папкам",
    "orphans": "файлы, чей владелец давно неактивен",
}


def _common(p: argparse.ArgumentParser) -> None:
    src = p.add_argument_group("источник")
    src.add_argument("-C", "--repo", default=".", help="путь к git-репозиторию (по умолчанию текущая папка)")
    src.add_argument("--log-file", help="читать сохранённый вывод `git-pulse dump` вместо запуска git")
    f = p.add_argument_group("фильтры")
    f.add_argument("--since", help="с даты ГГГГ-ММ-ДД (включительно)")
    f.add_argument("--until", help="по дату ГГГГ-ММ-ДД (включительно)")
    f.add_argument("--author", action="append", default=[], help="только авторы (подстрока имени/email); можно повторять")
    f.add_argument("--exclude-author", action="append", default=[], help="исключить авторов (например, ботов)")
    f.add_argument("--include", action="append", default=[], help="только пути по шаблону (glob, 'src/' — папка)")
    f.add_argument("--exclude", action="append", default=[], help="исключить пути по шаблону")
    f.add_argument("--aliases", help="JSON-файл псевдонимов {\"Имя\": [\"email\", \"старое имя\"]}")
    f.add_argument("--include-merges", action="store_true", help="учитывать merge-коммиты")
    f.add_argument("--all-files", action="store_true", help="учитывать и удалённые из HEAD файлы")
    o = p.add_argument_group("параметры анализа")
    o.add_argument("--top", type=int, default=20, help="сколько строк выводить (0 — все), по умолчанию 20")
    o.add_argument("--depth", type=int, default=1, help="глубина папок для bus factor (по умолчанию 1)")
    o.add_argument("--inactive-days", type=int, default=180, help="порог неактивности владельца, дней (180)")
    o.add_argument("--min-shared", type=int, default=3, help="минимум совместных изменений для связи (3)")
    o.add_argument("--min-degree", type=float, default=30.0, help="минимальная сила связи, %% (30)")
    o.add_argument("--period", choices=["week", "month"], default="week", help="шаг для timeline")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="git-pulse",
        description="Аналитика истории git: авторы, активность, горячие точки, связанность, bus factor.",
    )
    parser.add_argument("--version", action="version", version=f"git-pulse {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="КОМАНДА")

    for name, help_text in ANALYSIS_COMMANDS.items():
        p = sub.add_parser(name, help=help_text, description=help_text)
        _common(p)
        p.add_argument("--format", choices=["text", "json"], default="text", help="формат вывода")
        if name == "busfactor":
            p.add_argument("--fail-under", type=int, metavar="N",
                           help="код выхода 1, если bus factor проекта меньше N (для CI)")

    p = sub.add_parser("report", help="полный отчёт (text/json/html)", description="полный отчёт")
    _common(p)
    p.add_argument("-f", "--format", choices=["text", "json", "html"], default="text")
    p.add_argument("-o", "--output", help="файл для отчёта (по умолчанию stdout)")

    p = sub.add_parser("dump", help="сохранить сырую историю для --log-file",
                       description="сохранить вывод git log в формате git-pulse")
    p.add_argument("-C", "--repo", default=".")
    p.add_argument("--include-merges", action="store_true")
    p.add_argument("-o", "--output", help="файл (по умолчанию stdout)")

    p = sub.add_parser("demo", help="создать демо-репозиторий", description="создать демо-репозиторий")
    p.add_argument("dest", help="папка (пустая или несуществующая)")
    p.add_argument("--commits", type=int, default=160)
    p.add_argument("--seed", type=int, default=42)
    return parser


def _load(args):
    filters = Filters(
        since=parse_date(args.since), until=parse_date(args.until),
        authors=args.author, exclude_authors=args.exclude_author,
        include=args.include, exclude=args.exclude, include_merges=args.include_merges,
    )
    if filters.since and filters.until and filters.since > filters.until:
        raise ValueError("--since позже, чем --until")
    if args.log_file:
        text = Path(args.log_file).read_text(encoding="utf-8")
        existing = None
        repo_name = Path(args.log_file).stem
    else:
        repo = Path(args.repo).resolve()
        text = read_git_log(repo, include_merges=args.include_merges)
        existing = None if args.all_files else list_tracked_files(repo)
        repo_name = repo.name
    commits = follow_renames(parse_log(text))
    aliases = load_aliases(Path(args.aliases)) if args.aliases else None
    commits = unify_authors(commits, aliases)
    commits = filters.apply(commits)
    return commits, existing, repo_name, filters


def _write(text: str, output: Optional[str]) -> None:
    if output:
        Path(output).write_text(text, encoding="utf-8")
        print(f"Отчёт сохранён: {output}", file=sys.stderr)
    else:
        sys.stdout.write(text)


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:  # без команды — сводка по текущей папке
        args = parser.parse_args(["summary"])
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except (ValueError, OSError):
            pass
    try:
        if args.command == "demo":
            path = generate_demo(Path(args.dest), commits=args.commits, seed=args.seed)
            print(f"Демо-репозиторий создан: {path}")
            print(f"Попробуйте: python -m git_pulse report -C {path} -f html -o report.html")
            return 0
        if args.command == "dump":
            text = read_git_log(Path(args.repo).resolve(), include_merges=args.include_merges)
            _write(text, args.output)
            return 0

        commits, existing, repo_name, filters = _load(args)
        report = build_report(
            commits, repo_name=repo_name, top=args.top, existing=existing, depth=args.depth,
            inactive_days=args.inactive_days, min_shared=args.min_shared,
            min_degree=args.min_degree, period=args.period, filters=filters.describe(),
        )
        if args.command == "report":
            if args.format == "html":
                out = render_html(report)
            elif args.format == "json":
                out = render_json(report)
            else:
                out = render_text(report)
            _write(out, args.output)
            return 0

        section = args.command
        if args.format == "json":
            sys.stdout.write(render_json(report, [section]))
        else:
            sys.stdout.write(render_text(report, [section]))
        if section == "busfactor" and args.fail_under is not None:
            rows = report["busfactor"]
            project = rows[0]["bus_factor"] if rows else 0
            if project < args.fail_under:
                print(f"bus factor проекта {project} < {args.fail_under}", file=sys.stderr)
                return 1
        return 0
    except (GitError, ParseError, ValueError, FileExistsError, OSError) as exc:
        print(f"git-pulse: ошибка: {exc}", file=sys.stderr)
        return 2
