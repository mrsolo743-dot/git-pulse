import json
import subprocess

import pytest

from git_pulse.cli import main
from git_pulse.report import build_report, render_html, render_json, render_text, table
from git_pulse.gitlog import parse_log


def test_demo_repo_structure(demo_repo):
    out = subprocess.run(["git", "log", "--oneline"], cwd=demo_repo, capture_output=True, text=True)
    assert len(out.stdout.splitlines()) == 61  # 60 + коммит с .mailmap
    assert (demo_repo / ".mailmap").exists()


def test_demo_refuses_non_empty(tmp_path):
    (tmp_path / "x").write_text("1")
    assert main(["demo", str(tmp_path)]) == 2


def test_summary_command(demo_repo, capsys):
    assert main(["summary", "-C", str(demo_repo)]) == 0
    out = capsys.readouterr().out
    assert "Коммитов: 61" in out
    assert "авторов: 5" in out  # .mailmap свёл старый адрес Глеба


def test_json_section(demo_repo, capsys):
    assert main(["hotspots", "-C", str(demo_repo), "--format", "json", "--top", "3"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert set(data) == {"meta", "hotspots"}
    assert len(data["hotspots"]) == 3
    assert data["hotspots"][0]["score"] == 100.0


def test_existing_files_only_by_default(demo_repo, capsys):
    main(["hotspots", "-C", str(demo_repo), "--format", "json", "--top", "0"])
    paths = {r["path"] for r in json.loads(capsys.readouterr().out)["hotspots"]}
    tracked = set(subprocess.run(["git", "ls-files"], cwd=demo_repo, capture_output=True,
                                 text=True).stdout.split())
    assert paths <= tracked


def test_filters_via_cli(demo_repo, capsys):
    main(["authors", "-C", str(demo_repo), "--format", "json", "--author", "alina"])
    rows = json.loads(capsys.readouterr().out)["authors"]
    assert [r["author"] for r in rows] == ["Алина Смирнова"]
    main(["hotspots", "-C", str(demo_repo), "--format", "json", "--include", "src/ui/"])
    rows = json.loads(capsys.readouterr().out)["hotspots"]
    assert rows and all(r["path"].startswith("src/ui/") for r in rows)


def test_since_after_until_is_error(demo_repo, capsys):
    assert main(["summary", "-C", str(demo_repo), "--since", "2026-05-01", "--until", "2026-01-01"]) == 2
    assert "позже" in capsys.readouterr().err


def test_busfactor_fail_under(demo_repo):
    assert main(["busfactor", "-C", str(demo_repo), "--fail-under", "1"]) == 0
    assert main(["busfactor", "-C", str(demo_repo), "--fail-under", "99"]) == 1


def test_dump_and_log_file_roundtrip(demo_repo, tmp_path, capsys):
    dump = tmp_path / "history.log"
    assert main(["dump", "-C", str(demo_repo), "-o", str(dump)]) == 0
    capsys.readouterr()
    main(["summary", "--log-file", str(dump), "--format", "json"])
    from_file = json.loads(capsys.readouterr().out)["summary"]
    main(["summary", "-C", str(demo_repo), "--format", "json"])
    from_repo = json.loads(capsys.readouterr().out)["summary"]
    assert from_file == from_repo


@pytest.mark.parametrize("fmt, marker", [("text", "== Горячие точки =="), ("json", '"hotspots"'),
                                         ("html", "<!doctype html>")])
def test_report_formats(demo_repo, tmp_path, fmt, marker):
    out = tmp_path / f"report.{fmt}"
    assert main(["report", "-C", str(demo_repo), "-f", fmt, "-o", str(out)]) == 0
    assert marker in out.read_text(encoding="utf-8")


def test_not_a_repo(tmp_path, capsys):
    assert main(["summary", "-C", str(tmp_path)]) == 2
    assert "ошибка" in capsys.readouterr().err


def test_empty_repo(tmp_path, capsys):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    assert main(["report", "-C", str(tmp_path)]) == 0
    assert "Коммитов не найдено" in capsys.readouterr().out


def test_html_escapes_script_breakout(log_text):
    commits = parse_log(log_text.replace("Анна", "</script><script>alert(1)</script>"))
    html = render_html(build_report(commits, repo_name="<b>x</b>"))
    assert "</script><script>alert(1)" not in html
    assert "<title>git-pulse — &lt;b&gt;x&lt;/b&gt;</title>" in html


def test_render_json_and_text_sections(log_text):
    report = build_report(parse_log(log_text))
    assert set(json.loads(render_json(report, ["summary"]))) == {"meta", "summary"}
    text = render_text(report, ["coupling"])
    assert "Связанные файлы" in text and "Сводка" not in text


def test_table_alignment():
    out = table(["Имя", "N"], [["Аня", 5], ["Борис", 12]], numeric={1})
    lines = out.splitlines()
    assert lines[2].endswith(" 5") and lines[3].endswith("12")
    assert len({len(l) for l in lines[1:]}) == 1
