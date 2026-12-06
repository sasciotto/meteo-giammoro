"""Maritime observatory integration: preserve existing home, charts, source integrity."""
from pathlib import Path

import site_prepare


def test_published_site_registers_one_shared_maritime_view():
    original = Path("index.html").read_text(encoding="utf-8")
    page = site_prepare.transform(original)
    assert 'id="homeBtn"' in original
    assert 'id="expertBtn"' in original
    assert 'id="themeToggle"' in original
    assert "maritime_observatory_ui.js" in Path("site_prepare.py").read_text(encoding="utf-8")
    assert "Osservatorio Marittimo" in page
    assert "maritime-only" in page
    assert "maritimeBtn" in page
    assert "window.renderMaritimeObservatoryHealth" in page
    assert "window.renderAisPanel" in page
    assert "window.renderAisHistoryPanel" in page
    assert "window.renderAisMeteoPanel" in page
    assert page.count('id="themeToggle"') == 1
    assert 'id="homeObservationStrip"' in page


def test_maritime_script_is_loaded_after_the_existing_ais_and_tools():
    scripts = site_prepare._dashboard_scripts()
    assert scripts.index("window.getMaritimeAisStatus") < scripts.index("window.openMaritimeObservatory")
    assert scripts.index("window.getMaritimeHistoryStatus") < scripts.index("window.openMaritimeObservatory")
    assert scripts.index("window.renderAisPanel") < scripts.index("window.openMaritimeObservatory")
    assert scripts.index("const TABS =") < scripts.index("window.openMaritimeObservatory")


def test_no_duplicate_map_or_external_ais_request_in_new_module():
    script = Path("maritime_observatory_ui.js").read_text(encoding="utf-8")
    existing = Path("ais_ui.js").read_text(encoding="utf-8")
    assert "window.renderAisPanel?.(lastData||{})" in script
    assert "window.getMaritimeAisStatus" in script
    assert "getAISCard()" not in script
    assert "toolsPanel-ais" not in script
    assert '<div id="toolsAisResult" aria-live="polite">' in script
    assert script.count('id="toolsAisResult"') == 1
    tools_source = Path("tools_ui.js").read_text(encoding="utf-8")
    assert "['ais','Navi AIS']" not in tools_source
    assert "toolsPanel-ais" not in tools_source
    assert "toolsTab-ais" not in tools_source
    assert "toolsOpenMaritime" not in tools_source
    assert "window.renderMaritimeObservatoryHealth" in script
    assert "mode-maritime" in existing
    assert "fetch(" not in script
    assert "L.map(" not in script
    assert "openwaters.io/v1/vessels" not in script
    assert "currentVessels" in existing


def test_source_freshness_guards_and_non_navigation_disclaimer():
    script = Path("maritime_observatory_ui.js").read_text(encoding="utf-8")
    for needle in [
        "freshness(ais.retrieved_at,35)",
        "freshness(diag.retrieved_at,35)",
        "freshness(wind.generated_at,45)",
        "freshness(marine.retrieved_at,180)",
        "freshness(history.last_at,35)",
        "wind.is_previous_forecast!==true",
        "marine.status==='ok'",
        "non è idoneo per navigazione",
        "copertura completa",
    ]:
        assert needle in script


def test_mode_preserved_after_auto_update():
    source = Path("auto_refresh_ui.js").read_text(encoding="utf-8")
    assert "document.body.classList.contains('mode-maritime')" in source
    assert "state.mode === 'maritime'" in source
    assert "document.getElementById('maritimeBtn')?.click()" in source


def test_workflow_triggers_for_maritime_view_without_new_provider():
    workflow = Path(".github/workflows/update-weather.yml").read_text(encoding="utf-8")
    validation = Path(".github/workflows/validate-code.yml").read_text(encoding="utf-8")
    assert '      - "maritime_observatory_ui.js"' in workflow
    assert "node --check maritime_observatory_ui.js" in validation
    assert "node tests/maritime_observatory_browser.test.js" in validation
    assert "ais_history_persist.py" in workflow
    assert "ais_history.json" in workflow
