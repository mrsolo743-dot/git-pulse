"""Проверка HTML-отчёта в настоящем браузере (пропускается без Playwright/Chromium)."""

import pytest

from git_pulse.cli import main

sync_api = pytest.importorskip("playwright.sync_api")


@pytest.fixture(scope="module")
def page_url(demo_repo, tmp_path_factory):
    out = tmp_path_factory.mktemp("html") / "report.html"
    assert main(["report", "-C", str(demo_repo), "-f", "html", "-o", str(out)]) == 0
    return out.as_uri()


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as exc:  # браузер не установлен
            pytest.skip(f"Chromium недоступен: {exc}")
        yield b
        b.close()


def test_report_renders_and_interacts(browser, page_url):
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: m.type == "error" and errors.append(m.text))
    page.goto(page_url)

    assert page.locator(".stat").count() == 8
    assert page.locator("rect.hm").count() == 7 * 24
    assert page.locator("rect.tl").count() > 10

    page.click("#tabs button[data-target=s-authors]")
    assert page.locator("#authors tbody tr").count() == 5

    page.click("#tabs button[data-target=s-hotspots]")
    total = page.locator("#hotspots tbody tr").count()
    page.fill("#hs-filter", "src/ui/")
    filtered = page.locator("#hotspots tbody tr").count()
    assert 0 < filtered < total
    page.click("#hotspots th[data-key=path]")
    first = page.locator("#hotspots tbody tr td").first.inner_text()
    page.click("#hotspots th[data-key=path]")
    assert page.locator("#hotspots tbody tr td").first.inner_text() != first

    page.click("#tabs button[data-target=s-coupling]")
    assert page.locator("#coupling tbody tr").count() >= 1

    page.click("#tabs button[data-target=s-bus]")
    assert page.locator("#bus tbody tr").first.inner_text().startswith("(весь проект)")
    assert "#s-bus" in page.url

    page.click("#theme")
    assert page.evaluate("document.documentElement.dataset.theme") in ("dark", "light")
    assert errors == []


def test_report_mobile_has_no_page_scroll(browser, page_url):
    page = browser.new_page(viewport={"width": 390, "height": 800})
    page.goto(page_url)
    assert not page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
