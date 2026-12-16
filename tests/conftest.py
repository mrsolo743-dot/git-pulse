import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from git_pulse.gitlog import FIELD_SEP, RECORD_SEP  # noqa: E402


def make_log(entries):
    """Собирает текст в формате `git log --numstat` git-pulse.

    entries: (sha, автор, email, unix_ts, iso_с_поясом, [(added, deleted, path), ...][, parents])
    """
    out = []
    for e in entries:
        sha, author, email, ts, iso, files = e[:6]
        parents = e[6] if len(e) > 6 else "p" + sha
        header = FIELD_SEP.join([sha, author, email, str(ts), iso, parents, f"msg {sha}"])
        lines = [f"{a}\t{d}\t{p}" for a, d, p in files]
        out.append(RECORD_SEP + header + "\n" + "\n".join(lines) + "\n")
    return "\n".join(out)


@pytest.fixture
def log_text():
    # 2026-01-05 — понедельник. +0500: 1767589200 = 2026-01-05 10:00 +05:00
    base = 1767589200
    day = 86400
    return make_log([
        ("a1", "Анна", "anna@x.io", base, "2026-01-05 10:00:00 +0500",
         [(10, 0, "src/core.py"), (5, 0, "tests/test_core.py")]),
        ("a2", "Борис", "boris@x.io", base + day, "2026-01-06 10:00:00 +0500",
         [(3, 1, "src/core.py"), (2, 0, "tests/test_core.py")]),
        ("a3", "Анна", "anna@x.io", base + 2 * day, "2026-01-07 10:00:00 +0500",
         [(4, 4, "src/core.py"), (1, 1, "tests/test_core.py"), (7, 0, "README.md")]),
        ("a4", "Anna K", "ANNA@x.io", base + 3 * day, "2026-01-08 10:00:00 +0500",
         [(1, 0, "src/{core.py => engine.py}"), (1, 0, "tests/test_core.py")]),
        ("a5", "Борис", "boris@x.io", base + 9 * day + 48600, "2026-01-14 23:30:00 +0500",
         [(-1, -1, "assets/logo.png"), (8, 2, "src/engine.py")]),
    ]).replace("-1\t-1\t", "-\t-\t")


@pytest.fixture(scope="session")
def demo_repo(tmp_path_factory):
    if shutil.which("git") is None:
        pytest.skip("git не установлен")
    from git_pulse.demo import generate_demo
    path = tmp_path_factory.mktemp("demo") / "repo"
    generate_demo(path, commits=60, seed=7)
    return path
