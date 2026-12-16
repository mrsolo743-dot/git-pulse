import pytest

from git_pulse.gitlog import ParseError, follow_renames, parse_log, split_rename
from conftest import make_log


def test_parse_basic_fields(log_text):
    commits = parse_log(log_text)
    assert [c.sha for c in commits] == ["a1", "a2", "a3", "a4", "a5"]
    first = commits[0]
    assert first.author == "Анна"
    assert first.tz_minutes == 300
    assert first.local_dt.hour == 10 and first.local_dt.weekday() == 0
    assert first.added == 15 and first.deleted == 0
    assert [f.path for f in first.files] == ["src/core.py", "tests/test_core.py"]


def test_email_lowercased(log_text):
    commits = parse_log(log_text)
    assert commits[3].email == "anna@x.io"


def test_binary_files_count_zero_lines(log_text):
    last = parse_log(log_text)[-1]
    logo = [f for f in last.files if f.path == "assets/logo.png"][0]
    assert logo.binary and logo.added == 0 and logo.deleted == 0
    assert last.local_dt.hour == 23


def test_sorted_chronologically():
    text = make_log([
        ("new", "A", "a@x", 200, "2026-01-01 00:00:00 +0000", [(1, 0, "f")]),
        ("old", "A", "a@x", 100, "2026-01-01 00:00:00 +0000", [(1, 0, "f")]),
    ])
    assert [c.sha for c in parse_log(text)] == ["old", "new"]


@pytest.mark.parametrize("raw, new, old", [
    ("src/a.py", "src/a.py", None),
    ("src/{core.py => engine.py}", "src/engine.py", "src/core.py"),
    ("{old => new}/x.py", "new/x.py", "old/x.py"),
    ("src/{ => sub}/x.py", "src/sub/x.py", "src/x.py"),
    ("src/{sub => }/x.py", "src/x.py", "src/sub/x.py"),
    ("a.txt => b.txt", "b.txt", "a.txt"),
])
def test_split_rename(raw, new, old):
    assert split_rename(raw) == (new, old)


def test_follow_renames_joins_history(log_text):
    commits = follow_renames(parse_log(log_text))
    paths = [f.path for c in commits for f in c.files if f.path.startswith("src/")]
    assert "src/core.py" not in paths
    assert paths.count("src/engine.py") == 5


def test_follow_renames_chain():
    text = make_log([
        ("1", "A", "a@x", 1, "2026-01-01 00:00:00 +0000", [(1, 0, "a.py")]),
        ("2", "A", "a@x", 2, "2026-01-01 00:00:00 +0000", [(0, 0, "a.py => b.py")]),
        ("3", "A", "a@x", 3, "2026-01-01 00:00:00 +0000", [(0, 0, "b.py => c.py")]),
    ])
    commits = follow_renames(parse_log(text))
    assert {f.path for c in commits for f in c.files} == {"c.py"}


def test_bad_header_raises():
    with pytest.raises(ParseError):
        parse_log("\x1eonly\x1ftwo")


def test_bad_timestamp_raises():
    with pytest.raises(ParseError):
        parse_log(make_log([("x", "A", "a@x", "abc", "2026-01-01 00:00:00 +0000", [])]))


def test_empty_text():
    assert parse_log("") == []


def test_negative_timezone():
    text = make_log([("x", "A", "a@x", 1767589200, "2026-01-04 21:30:00 -0730", [(1, 0, "f")])])
    c = parse_log(text)[0]
    assert c.tz_minutes == -450
    assert c.local_dt.hour == 21 and c.local_dt.minute == 30


def test_merge_detection():
    text = make_log([("m", "A", "a@x", 1, "2026-01-01 00:00:00 +0000", [], "p1 p2")])
    assert parse_log(text)[0].is_merge
