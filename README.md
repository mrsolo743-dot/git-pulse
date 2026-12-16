# git-pulse

[![tests](https://github.com/mrsolo743-dot/git-pulse/actions/workflows/tests.yml/badge.svg)](https://github.com/mrsolo743-dot/git-pulse/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**git-pulse** анализирует историю git-репозитория из командной строки. Он показывает, кто и когда меняет код, какие файлы стали «горячими точками», какие файлы всегда меняются вместе и насколько проект зависит от одного человека (bus factor).

Работает на чистом Python 3.9+, без сторонних зависимостей. Результат выводится в терминал, в JSON или в автономный интерактивный HTML-отчёт (один файл, работает офлайн).

![Обзор HTML-отчёта](docs/screenshot-overview.png)

## Возможности

- **Разбор истории** — `git log --numstat` без библиотек; учитывает `.mailmap`, переименования файлов (история не рвётся) и бинарные файлы.
- **Объединение авторов** — один email с разными именами сводится к одному человеку; для сложных случаев есть JSON-файл псевдонимов.
- **Фильтры** — по датам (`--since/--until`), авторам (`--author/--exclude-author`), путям (`--include/--exclude`, glob или `папка/`) и merge-коммитам.
- **Авторы** — коммиты, доля, добавленные и удалённые строки, файлы, активные дни, первый и последний коммит.
- **Тепловая карта** — день недели × час в локальном времени автора.
- **Активность** — по неделям или месяцам; пустые периоды тоже показываются.
- **Горячие точки** — оценка по числу ревизий, объёму изменений и числу авторов; владелец файла и его доля.
- **Связанность** — пары файлов, которые часто попадают в один коммит. Массовые коммиты, например форматирование, не учитываются.
- **Bus factor** — по проекту и по папкам выбранной глубины; есть `--fail-under N` для CI.
- **«Осиротевшие» файлы** — файлы, владелец которых давно не коммитил.
- **Отчёты** — text, JSON и HTML с вкладками, сортировкой, фильтром, подсказками, тёмной темой и мобильной вёрсткой.
- **`dump` / `--log-file`** — историю можно сохранить один раз и анализировать без репозитория.
- **`demo`** — генератор детерминированного демо-репозитория с «живой» историей: 5 авторов, переименование, `.mailmap`, ушедший разработчик.

## Пример вывода

```text
$ git-pulse hotspots -C demo-repo --top 5
git-pulse 1.0.0 — demo-repo

== Горячие точки ==
#  Файл                  Оценка  Ревизии  Churn  Авторы  Владелец        Доля %
─  ────────────────────  ──────  ───────  ─────  ──────  ──────────────  ──────
1  tests/test_engine.py   100.0       44    648       2  Алина Смирнова    85.5
2  src/ui/components.js    81.1       31    268       2  Вера Ли           86.6
3  src/ui/app.js           78.4       26    505       2  Вера Ли           88.1
4  src/api/routes.py       71.6       21    396       2  Борис Ким         55.1
5  src/api/schemas.py      67.0       20    186       2  Борис Ким         60.2

$ git-pulse coupling -C demo-repo
== Связанные файлы (меняются вместе) ==
Файл A              Файл B                Вместе  Связь %
──────────────────  ────────────────────  ──────  ───────
src/ui/app.js       src/ui/components.js      23     80.7
src/api/routes.py   src/api/schemas.py        14     68.3
src/core/engine.py  tests/test_engine.py      16     48.5
```

| Горячие точки | Bus factor (тёмная тема) |
|---|---|
| ![Горячие точки](docs/screenshot-hotspots.png) | ![Bus factor](docs/screenshot-busfactor-dark.png) |

## Установка

Нужны Python 3.9+ и установленный `git`.

```bash
git clone https://github.com/mrsolo743-dot/git-pulse.git
cd git-pulse
pip install .            # появится команда git-pulse
# или без установки: python -m git_pulse ...
```

## Запуск

```bash
# демо-репозиторий и HTML-отчёт по нему
git-pulse demo demo-repo
git-pulse report -C demo-repo -f html -o report.html

# свой проект
git-pulse                                   # сводка по текущей папке
git-pulse authors -C ~/code/my-project
git-pulse hotspots --since 2026-01-01 --exclude "*.lock" --exclude docs/
git-pulse coupling --min-shared 5 --min-degree 50
git-pulse busfactor --depth 2 --fail-under 2  # код 1, если bus factor < 2
git-pulse orphans --inactive-days 90
git-pulse timeline --period month
git-pulse report -f json -o report.json

# псевдонимы авторов
git-pulse authors --aliases examples/aliases.example.json

# анализ без доступа к репозиторию
git-pulse dump -C ~/code/my-project -o history.log
git-pulse report --log-file history.log -f html -o report.html
```

Общие параметры команд анализа: `-C/--repo`, `--log-file`, `--since`, `--until`, `--author`, `--exclude-author`, `--include`, `--exclude`, `--aliases`, `--include-merges`, `--all-files` (учитывать файлы, удалённые из HEAD), `--top` (0 — без ограничения), `--depth`, `--inactive-days`, `--min-shared`, `--min-degree`, `--period`, `--format text|json`.

Коды выхода: `0` — успех, `1` — не выполнено условие `--fail-under`, `2` — ошибка (не репозиторий, неверная дата, плохой файл псевдонимов и т. п.).

## Тесты

```bash
pip install -e ".[dev]"
python -m playwright install chromium   # для браузерных тестов HTML-отчёта
pytest -q
```

71 тест: парсер `git log`, переименования, фильтры, псевдонимы, все метрики на вручную рассчитанных примерах, CLI на сгенерированном репозитории, круговой путь `dump` → `--log-file`, экранирование HTML и проверка отчёта в Chromium (вкладки, сортировка, фильтр, тема, отсутствие ошибок в консоли, мобильная ширина). Если Playwright не установлен, браузерные тесты пропускаются.

## Структура проекта

```text
git-pulse/
├── git_pulse/
│   ├── __init__.py        # версия
│   ├── __main__.py        # python -m git_pulse
│   ├── cli.py             # argparse, команды, коды выхода
│   ├── gitlog.py          # запуск git log, парсер, переименования
│   ├── filters.py         # фильтры, псевдонимы и объединение авторов
│   ├── metrics.py         # сводка, авторы, heatmap, timeline, hotspots, coupling, bus factor, orphans
│   ├── report.py          # сборка отчёта, текстовые таблицы, JSON, HTML
│   ├── demo.py            # генератор демо-репозитория
│   └── assets/report.html # шаблон автономного HTML-отчёта (CSS + JS внутри)
├── tests/                 # pytest + Playwright
├── examples/aliases.example.json
├── docs/                  # скриншоты
├── .github/workflows/tests.yml
├── pyproject.toml
├── LICENSE
└── README.md
```

Подробности об устройстве кода — в [ОБЪЯСНЕНИЕ.md](ОБЪЯСНЕНИЕ.md).

## Лицензия

MIT — см. [LICENSE](LICENSE).
