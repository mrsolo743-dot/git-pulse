"""Чтение и разбор истории git (``git log --numstat``) без сторонних библиотек."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional

RECORD_SEP = "\x1e"
FIELD_SEP = "\x1f"
# %aN/%aE учитывают .mailmap репозитория.
LOG_FORMAT = "%x1e%H%x1f%aN%x1f%aE%x1f%at%x1f%ai%x1f%P%x1f%s"

_BRACE_RENAME = re.compile(r"^(.*)\{(.*) => (.*)\}(.*)$")
_TZ = re.compile(r"([+-])(\d{2})(\d{2})$")


class GitError(RuntimeError):
    """Ошибка запуска git или чтения репозитория."""


class ParseError(ValueError):
    """Вывод git log не соответствует ожидаемому формату."""


@dataclass(frozen=True)
class FileChange:
    path: str
    added: int
    deleted: int
    binary: bool = False
    old_path: Optional[str] = None

    @property
    def churn(self) -> int:
        return self.added + self.deleted


@dataclass(frozen=True)
class Commit:
    sha: str
    author: str
    email: str
    timestamp: int
    tz_minutes: int
    parents: tuple
    subject: str
    files: tuple = field(default_factory=tuple)

    @property
    def is_merge(self) -> bool:
        return len(self.parents) > 1

    @property
    def local_dt(self) -> datetime:
        """Время коммита в часовом поясе автора."""
        tz = timezone(timedelta(minutes=self.tz_minutes))
        return datetime.fromtimestamp(self.timestamp, tz)

    @property
    def added(self) -> int:
        return sum(f.added for f in self.files)

    @property
    def deleted(self) -> int:
        return sum(f.deleted for f in self.files)

    @property
    def churn(self) -> int:
        return self.added + self.deleted


def git_log_command(include_merges: bool = False) -> List[str]:
    cmd = [
        "git", "-c", "core.quotepath=off", "log", "--numstat", "-M",
        "--date=iso", "--pretty=format:" + LOG_FORMAT,
    ]
    if not include_merges:
        cmd.append("--no-merges")
    return cmd


def read_git_log(repo: Path, include_merges: bool = False) -> str:
    """Запускает git log в репозитории и возвращает сырой вывод."""
    repo = Path(repo)
    if not repo.exists():
        raise GitError(f"папка не найдена: {repo}")
    try:
        proc = subprocess.run(
            git_log_command(include_merges), cwd=repo, capture_output=True,
            text=True, encoding="utf-8", errors="replace",
        )
    except FileNotFoundError as exc:  # git не установлен
        raise GitError("git не найден в PATH") from exc
    if proc.returncode != 0:
        msg = proc.stderr.strip() or "неизвестная ошибка"
        if "does not have any commits" in msg:
            return ""
        raise GitError(f"git log завершился с ошибкой: {msg}")
    return proc.stdout


def list_tracked_files(repo: Path) -> Optional[set]:
    """Файлы, существующие в HEAD (None, если получить не удалось)."""
    try:
        proc = subprocess.run(
            ["git", "-c", "core.quotepath=off", "ls-files"], cwd=repo,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )
    except FileNotFoundError:
        return None
    if proc.returncode != 0:
        return None
    return {line for line in proc.stdout.splitlines() if line}


def split_rename(path: str):
    """Возвращает (новый_путь, старый_путь|None) для записи numstat."""
    if " => " not in path:
        return path, None
    m = _BRACE_RENAME.match(path)
    if m:
        pre, old, new, post = m.groups()
        new_path = (pre + new + post).replace("//", "/")
        old_path = (pre + old + post).replace("//", "/")
        return new_path, old_path
    old, new = path.split(" => ", 1)
    return new, old


def _parse_tz(iso_date: str) -> int:
    m = _TZ.search(iso_date.strip())
    if not m:
        return 0
    sign = -1 if m.group(1) == "-" else 1
    return sign * (int(m.group(2)) * 60 + int(m.group(3)))


def parse_log(text: str) -> List[Commit]:
    """Разбирает вывод ``git log`` в формате LOG_FORMAT с ``--numstat``.

    Возвращает коммиты в хронологическом порядке (от старых к новым).
    """
    commits: List[Commit] = []
    for chunk in text.split(RECORD_SEP)[1:]:
        lines = chunk.replace("\r\n", "\n").split("\n")
        header = lines[0].split(FIELD_SEP)
        if len(header) != 7:
            raise ParseError(
                f"ожидалось 7 полей в заголовке коммита, получено {len(header)}: {lines[0][:80]!r}"
            )
        sha, author, email, ts, iso, parents, subject = header
        try:
            timestamp = int(ts)
        except ValueError as exc:
            raise ParseError(f"некорректная метка времени {ts!r} в коммите {sha[:8]}") from exc
        files = []
        for line in lines[1:]:
            if not line.strip():
                continue
            parts = line.split("\t", 2)
            if len(parts) != 3:
                continue
            a, d, raw_path = parts
            binary = a == "-" or d == "-"
            path, old = split_rename(raw_path)
            files.append(FileChange(
                path=path,
                added=0 if binary else int(a),
                deleted=0 if binary else int(d),
                binary=binary,
                old_path=old,
            ))
        commits.append(Commit(
            sha=sha, author=author.strip(), email=email.strip().lower(),
            timestamp=timestamp, tz_minutes=_parse_tz(iso),
            parents=tuple(p for p in parents.split() if p),
            subject=subject, files=tuple(files),
        ))
    commits.sort(key=lambda c: c.timestamp)
    return commits


def follow_renames(commits: Iterable[Commit]) -> List[Commit]:
    """Переписывает старые имена файлов на последние, чтобы история не рвалась при переименовании."""
    commits = list(commits)
    mapping: Dict[str, str] = {}
    for c in commits:  # хронологический порядок
        for f in c.files:
            if f.old_path and f.old_path != f.path:
                mapping[f.old_path] = f.path
                mapping.pop(f.path, None)  # новое имя снова «живое»

    def final(path: str) -> str:
        seen = set()
        while path in mapping and path not in seen:
            seen.add(path)
            path = mapping[path]
        return path

    result = []
    for c in commits:
        new_files = tuple(replace(f, path=final(f.path)) for f in c.files)
        result.append(replace(c, files=new_files))
    return result
