"""Генератор детерминированного демо-репозитория с «живой» историей."""

from __future__ import annotations

import os
import random
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional

# имя, email, часовой пояс (мин), часы работы, модули, начало и конец активности (дни от старта), вес
AUTHORS = [
    ("Алина Смирнова", "alina@example.com", 300, (10, 19), ["core", "tests"], 0, 365, 5),
    ("Борис Ким", "boris@example.com", 300, (19, 24), ["api"], 0, 120, 4),
    ("Вера Ли", "vera@example.com", 300, (9, 18), ["ui"], 20, 365, 3),
    ("Глеб Орлов", "gleb@example.com", 180, (11, 20), ["docs", "tests", "config"], 0, 365, 2),
    ("Дана Нурланова", "dana@example.com", 300, (12, 22), ["ui", "api"], 200, 365, 3),
]
# Глеб иногда коммитит со старого адреса — .mailmap сводит его к одному человеку
OLD_EMAIL = ("gleb", "gleb.orlov@old.example.com")

MODULES: Dict[str, List[str]] = {
    "core": ["src/core/engine.py", "src/core/models.py", "src/core/utils.py"],
    "api": ["src/api/routes.py", "src/api/auth.py", "src/api/schemas.py"],
    "ui": ["src/ui/app.js", "src/ui/components.js", "src/ui/styles.css"],
    "tests": ["tests/test_engine.py", "tests/test_api.py"],
    "docs": ["docs/README.md", "docs/CHANGELOG.md"],
    "config": ["config/settings.toml"],
}
# файлы, которые обычно меняются вместе
COUPLED = {
    "src/core/engine.py": "tests/test_engine.py",
    "src/api/routes.py": "src/api/schemas.py",
    "src/ui/app.js": "src/ui/components.js",
}
VERBS = {
    "core": ["ускорить расчёт", "добавить кэш", "исправить граничный случай", "рефакторинг движка"],
    "api": ["новый эндпоинт", "валидация запросов", "исправить авторизацию", "пагинация"],
    "ui": ["новая карточка", "адаптивная вёрстка", "тёмная тема", "исправить отступы"],
    "tests": ["тесты для движка", "фикстуры", "исправить флаки-тест"],
    "docs": ["обновить README", "записать изменения", "описать API"],
    "config": ["настройки окружения", "обновить параметры"],
}
KIND = {"core": "feat", "api": "feat", "ui": "feat", "tests": "test", "docs": "docs", "config": "chore"}
RENAME_AT = 70
START = datetime(2025, 11, 17, tzinfo=timezone.utc)


def _git(repo: Path, *args: str, env: Optional[dict] = None) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, env=env)


def generate_demo(dest: Path, commits: int = 160, seed: int = 42) -> Path:
    """Создаёт git-репозиторий в ``dest`` (папка должна быть пустой или отсутствовать)."""
    dest = Path(dest)
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError(f"папка {dest} не пуста")
    dest.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(seed)
    base_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    base_env.update({"GIT_CONFIG_NOSYSTEM": "1", "HOME": str(dest), "LC_ALL": "C.UTF-8"})
    _git(dest, "init", "-q", env=base_env)
    _git(dest, "checkout", "-q", "-b", "main", env=base_env)
    _git(dest, "config", "commit.gpgsign", "false", env=base_env)
    _git(dest, "config", "user.name", "demo", env=base_env)
    _git(dest, "config", "user.email", "demo@example.com", env=base_env)

    # моменты коммитов: равномерно по году с небольшими «рывками» перед релизами
    days = sorted(rnd.choice(range(0, 358)) for _ in range(commits))
    renamed = False
    for i, day in enumerate(days):
        candidates = [a for a in AUTHORS if a[5] <= day < a[6]]
        author = rnd.choices(candidates, weights=[a[7] for a in candidates])[0]
        name, email, tz, (h0, h1), modules, *_ = author
        if name == "Глеб Орлов" and rnd.random() < 0.35:
            name, email = OLD_EMAIL
        module = rnd.choice(modules)
        files = MODULES[module]
        if renamed:
            files = [f.replace("utils.py", "helpers.py") for f in files]
        hotspot = files[0]
        changed = {hotspot if rnd.random() < 0.55 else rnd.choice(files)}
        for f in list(changed):
            partner = COUPLED.get(f)
            if partner and rnd.random() < 0.75:
                changed.add(partner)
        if rnd.random() < 0.15:
            changed.add(rnd.choice(files))

        for rel in sorted(changed):
            path = dest / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
            if lines and rnd.random() < 0.4:
                for _ in range(rnd.randint(1, min(6, len(lines)))):
                    lines.pop(rnd.randrange(len(lines)))
            n_add = rnd.randint(2, 30 if rel == hotspot else 12)
            lines += [f"# {module}: изменение {i}.{k} ({name})" for k in range(n_add)]
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        weekend = rnd.random() < (0.25 if author[1] == "boris@example.com" else 0.07)
        local = START + timedelta(days=day)
        if weekend and local.weekday() < 5:
            local += timedelta(days=5 - local.weekday() + rnd.randint(0, 1))
        elif not weekend and local.weekday() >= 5:
            local -= timedelta(days=local.weekday() - rnd.randint(0, 4))
        hour = rnd.randrange(h0, h1)
        local = local.replace(hour=hour % 24, minute=rnd.randrange(60), second=i % 60)
        stamp = local.strftime("%Y-%m-%d %H:%M:%S") + f" {'+' if tz >= 0 else '-'}{abs(tz)//60:02d}{abs(tz)%60:02d}"
        env = dict(base_env, GIT_AUTHOR_NAME=name, GIT_AUTHOR_EMAIL=email, GIT_AUTHOR_DATE=stamp,
                   GIT_COMMITTER_NAME=name, GIT_COMMITTER_EMAIL=email, GIT_COMMITTER_DATE=stamp)

        if i == RENAME_AT and not renamed and (dest / "src/core/utils.py").exists():
            _git(dest, "mv", "src/core/utils.py", "src/core/helpers.py", env=env)
            renamed = True
        _git(dest, "add", "-A", env=env)
        msg = f"{KIND[module]}({module}): {rnd.choice(VERBS[module])}"
        if renamed and i == RENAME_AT:
            msg = "refactor(core): utils.py → helpers.py"
        _git(dest, "commit", "-q", "--allow-empty", "-m", msg, env=env)

    (dest / ".mailmap").write_text(
        "Глеб Орлов <gleb@example.com> gleb <gleb.orlov@old.example.com>\n", encoding="utf-8")
    env = dict(base_env, GIT_AUTHOR_NAME="Глеб Орлов", GIT_AUTHOR_EMAIL="gleb@example.com",
               GIT_AUTHOR_DATE="2026-11-12 12:00:00 +0300", GIT_COMMITTER_NAME="Глеб Орлов",
               GIT_COMMITTER_EMAIL="gleb@example.com", GIT_COMMITTER_DATE="2026-11-12 12:00:00 +0300")
    _git(dest, "add", ".mailmap", env=env)
    _git(dest, "commit", "-q", "-m", "chore: .mailmap для старого адреса", env=env)
    return dest
