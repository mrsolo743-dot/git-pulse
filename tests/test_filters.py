import json
from datetime import date

import pytest

from git_pulse.filters import (Filters, load_aliases, parse_date, path_matches,
                               unify_authors)
from git_pulse.gitlog import parse_log


def test_parse_date():
    assert parse_date("2026-01-05") == date(2026, 1, 5)
    assert parse_date(None) is None
    with pytest.raises(ValueError, match="ГГГГ-ММ-ДД"):
        parse_date("05.01.2026")


@pytest.mark.parametrize("path, pattern, ok", [
    ("src/core.py", "src/", True),
    ("pkg/tests/t.py", "tests/", True),
    ("src/core.py", "*.py", True),
    ("src/deep/x.min.js", "*.min.js", True),
    ("src/core.py", "docs/", False),
    ("README.md", "src/*", False),
])
def test_path_matches(path, pattern, ok):
    assert path_matches(path, pattern) is ok


def test_date_filter_uses_local_date(log_text):
    commits = parse_log(log_text)
    out = Filters(since=date(2026, 1, 6), until=date(2026, 1, 7)).apply(commits)
    assert [c.sha for c in out] == ["a2", "a3"]


def test_author_filters(log_text):
    commits = parse_log(log_text)
    assert {c.sha for c in Filters(authors=["борис"]).apply(commits)} == {"a2", "a5"}
    assert {c.sha for c in Filters(authors=["anna@x.io"]).apply(commits)} == {"a1", "a3", "a4"}
    assert {c.sha for c in Filters(exclude_authors=["boris"]).apply(commits)} == {"a1", "a3", "a4"}


def test_path_filters_trim_files_and_drop_empty(log_text):
    commits = parse_log(log_text)
    out = Filters(include=["README.md"]).apply(commits)
    assert [c.sha for c in out] == ["a3"]
    assert [f.path for f in out[0].files] == ["README.md"]
    out = Filters(exclude=["tests/", "*.png"]).apply(commits)
    assert all(not f.path.startswith("tests/") for c in out for f in c.files)
    assert all(f.path != "assets/logo.png" for c in out for f in c.files)


def test_merges_excluded_by_default():
    from conftest import make_log
    text = make_log([("m", "A", "a@x", 1, "2026-01-01 00:00:00 +0000", [], "p1 p2"),
                     ("c", "A", "a@x", 2, "2026-01-01 00:00:00 +0000", [(1, 0, "f")])])
    commits = parse_log(text)
    assert [c.sha for c in Filters().apply(commits)] == ["c"]
    assert len(Filters(include_merges=True).apply(commits)) == 2


def test_unify_same_email_uses_most_common_name(log_text):
    commits = unify_authors(parse_log(log_text))
    assert {c.author for c in commits} == {"Анна", "Борис"}


def test_aliases_file(tmp_path, log_text):
    f = tmp_path / "aliases.json"
    f.write_text(json.dumps({"Анна Каренина": ["anna@x.io"], "Борис Б.": "Борис"}), encoding="utf-8")
    mapping = load_aliases(f)
    commits = unify_authors(parse_log(log_text), mapping)
    assert {c.author for c in commits} == {"Анна Каренина", "Борис Б."}


@pytest.mark.parametrize("content, msg", [
    ("not json", "некорректный JSON"),
    ("[1, 2]", "объект"),
    ('{"A": [1]}', "списком строк"),
])
def test_aliases_errors(tmp_path, content, msg):
    f = tmp_path / "a.json"
    f.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=msg):
        load_aliases(f)


def test_aliases_missing_file(tmp_path):
    with pytest.raises(ValueError, match="не найден"):
        load_aliases(tmp_path / "nope.json")
