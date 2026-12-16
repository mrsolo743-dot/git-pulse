from datetime import date

import pytest

from git_pulse import metrics
from git_pulse.filters import unify_authors
from git_pulse.gitlog import follow_renames, parse_log
from conftest import make_log


@pytest.fixture
def commits(log_text):
    return unify_authors(follow_renames(parse_log(log_text)))


def test_summary(commits):
    s = metrics.summary(commits)
    assert s["commits"] == 5
    assert s["authors"] == 2
    assert s["files"] == 4  # src/engine.py, tests/test_core.py, README.md, assets/logo.png
    assert s["added"] == 10 + 5 + 3 + 2 + 4 + 1 + 7 + 1 + 1 + 8
    assert s["first"] == "2026-01-05" and s["last"] == "2026-01-14"
    assert s["span_days"] == 10 and s["active_days"] == 5
    assert s["top_author"] == "Анна"
    assert s["busiest_hour"] == 10


def test_summary_empty():
    assert metrics.summary([])["commits"] == 0


def test_author_stats(commits):
    rows = metrics.author_stats(commits)
    assert [r["author"] for r in rows] == ["Анна", "Борис"]
    anna = rows[0]
    assert anna["commits"] == 3 and anna["share"] == 60.0
    assert anna["first"] == "2026-01-05" and anna["last"] == "2026-01-08"
    assert anna["files"] == 3


def test_heatmap(commits):
    grid = metrics.heatmap(commits)
    assert len(grid) == 7 and all(len(r) == 24 for r in grid)
    assert sum(map(sum, grid)) == 5
    assert grid[0][10] == 1  # понедельник 10:00
    assert grid[2][23] == 1  # среда 23:30


def test_timeline_weeks_fill_gaps(commits):
    rows = metrics.timeline(commits, "week")
    assert [r["period"] for r in rows] == ["2026-01-05", "2026-01-12"]
    assert [r["commits"] for r in rows] == [4, 1]


def test_timeline_months_with_gap():
    text = make_log([
        ("1", "A", "a@x", 1767589200, "+0000", [(1, 0, "f")]),           # 2026-01-05
        ("2", "A", "a@x", 1767589200 + 70 * 86400, "+0000", [(1, 0, "f")]),  # март
    ])
    rows = metrics.timeline(parse_log(text), "month")
    assert [r["period"] for r in rows] == ["2026-01-01", "2026-02-01", "2026-03-01"]
    assert [r["commits"] for r in rows] == [1, 0, 1]


def test_timeline_bad_period():
    with pytest.raises(ValueError):
        metrics.timeline([], "day")


def test_hotspots_order_and_owner(commits):
    rows = metrics.hotspots(commits, top=0)
    assert rows[0]["path"] == "src/engine.py"
    assert rows[0]["score"] == 100.0
    assert rows[0]["revisions"] == 5 and rows[0]["authors"] == 2
    assert rows[0]["owner"] == "Анна"
    assert {r["path"] for r in rows} == {"src/engine.py", "tests/test_core.py", "README.md", "assets/logo.png"}


def test_hotspots_existing_filter(commits):
    rows = metrics.hotspots(commits, existing={"README.md"})
    assert [r["path"] for r in rows] == ["README.md"]


def test_hotspots_top(commits):
    assert len(metrics.hotspots(commits, top=2)) == 2


def test_coupling(commits):
    rows = metrics.coupling(commits, min_shared=3, min_degree=50)
    assert len(rows) == 1
    r = rows[0]
    assert (r["a"], r["b"]) == ("src/engine.py", "tests/test_core.py")
    assert r["shared"] == 4
    assert r["degree"] == round(100 * 4 / ((5 + 4) / 2), 1)


def test_coupling_ignores_huge_commits():
    files = [(1, 0, f"f{i}") for i in range(5)]
    text = make_log([(str(i), "A", "a@x", i, "+0000", files) for i in range(4)])
    commits = parse_log(text)
    assert metrics.coupling(commits, max_files=4) == []
    assert len(metrics.coupling(commits, max_files=5, top=0)) == 10


def test_directory_of():
    assert metrics.directory_of("a/b/c.py", 1) == "a/"
    assert metrics.directory_of("a/b/c.py", 2) == "a/b/"
    assert metrics.directory_of("c.py", 1) == "."


def test_bus_factor(commits):
    rows = metrics.bus_factor(commits)
    project = rows[0]
    assert project["directory"] == "(весь проект)"
    assert project["files"] == 4
    # Анна владеет engine.py, test_core.py, README.md; Борис — logo.png
    assert project["owners"] == {"Анна": 3, "Борис": 1}
    assert project["bus_factor"] == 1
    dirs = {r["directory"]: r for r in rows[1:]}
    assert set(dirs) == {".", "assets/", "src/", "tests/"}
    assert dirs["assets/"]["top_owner"] == "Борис"


def test_bus_factor_two_owners():
    text = make_log([
        ("1", "A", "a@x", 1, "+0000", [(5, 0, "x/1"), (5, 0, "x/2")]),
        ("2", "B", "b@x", 2, "+0000", [(5, 0, "x/3"), (5, 0, "x/4")]),
    ])
    rows = metrics.bus_factor(parse_log(text))
    assert rows[0]["bus_factor"] == 2  # уход одного оставит ровно половину — это ещё не «больше половины»


def test_bus_factor_threshold_validation(commits):
    with pytest.raises(ValueError):
        metrics.bus_factor(commits, threshold=1.5)


def test_orphans():
    text = make_log([
        ("1", "Old", "old@x", 1767589200, "+0000", [(10, 0, "legacy.py")]),
        ("2", "New", "new@x", 1767589200 + 200 * 86400, "+0000", [(1, 0, "fresh.py")]),
    ])
    commits = parse_log(text)
    rows = metrics.orphans(commits, inactive_days=180)
    assert [r["path"] for r in rows] == ["legacy.py"]
    assert rows[0]["idle_days"] == 200
    assert metrics.orphans(commits, inactive_days=250) == []
    assert metrics.orphans(commits, inactive_days=180, now=date(2026, 1, 6)) == []


def test_binary_file_has_owner(commits):
    stats = metrics.file_stats(commits)
    assert metrics.owner_of(stats["assets/logo.png"]) == ("Борис", 100.0)
