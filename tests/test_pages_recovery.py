"""Regression checks for repeated Pages deployment failures and public data fallback."""
from pathlib import Path


def test_pages_retries_without_recollecting():
    workflow = Path(".github/workflows/update-weather.yml").read_text(encoding="utf-8")
    assert "id: deployment" in workflow
    assert "id: deployment_retry" in workflow
    assert "steps.deployment.outcome == 'failure'" in workflow
    assert "uses: actions/deploy-pages@v4" in workflow
    assert workflow.count("uses: actions/deploy-pages@v4") == 2
    assert "Pages non pubblicata dopo due tentativi" in workflow
    assert "steps.weather_data_ready.outcome == 'success'" in workflow


def test_refresh_can_read_public_repo_when_pages_are_stale():
    refresh = Path("auto_refresh_ui.js").read_text(encoding="utf-8")
    assert "https://raw.githubusercontent.com/sasciotto/meteo-giammoro/main/data.json" in refresh
    assert "const PAGES_STALE_AFTER_MS = 25 * 60_000" in refresh
    assert "const REPOSITORY_RECHECK_MS = 5 * 60_000" in refresh
    assert "if (data?.meta?.schema_version === '2.1'" in refresh
    assert "Array.isArray(data.stations)" in refresh
    assert "await applyNewer(data, true, initial)" in refresh
    assert "pagesTimestamp >= Date.parse(window.meteoRenderedStamp || '')" in refresh
    assert "Dati dal repository GitHub · pubblicazione Pages in ritardo" in refresh
    assert "if (!isNewer(dataStamp(data))) return false" in refresh


def test_original_light_theme_and_weather_render_are_preserved():
    html = Path("index.html").read_text(encoding="utf-8")
    assert 'id="themeToggle"' in html
    assert "window.meteoRenderedStamp=nextStamp" in html
    assert "window.applyMeteoData=loadData" in html
