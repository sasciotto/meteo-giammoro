from pathlib import Path
import subprocess


def test_verification_ui_prioritizes_event_metrics_over_global_accuracy():
    js = Path("forecast_dashboard.js").read_text(encoding="utf-8")

    assert "event_metrics" in js
    for label in (
        "Campioni evento",
        "TP",
        "FP",
        "FN",
        "POD",
        "FAR",
        "CSI",
        "Balanced accuracy",
        "Campioni ETA",
        "Campioni traiettoria",
    ):
        assert label in js

    assert "Accuracy globale" in js
    assert "metrica secondaria" in js
    assert js.index("Campioni evento") < js.index("Accuracy globale")
    assert "nessun evento osservato finora" in js


def test_numeric_formatter_keeps_missing_values_unavailable():
    js = Path("forecast_dashboard.js").read_text(encoding="utf-8")

    assert "value === null || value === undefined || value === ''" in js
    assert "return null;" in js


def test_home_shows_simple_nowcast_before_hourly_forecast_with_indicators():
    js = Path("forecast_dashboard.js").read_text(encoding="utf-8")

    assert "nowcast_simple" in js
    assert "Prossime 3 ore" in js
    assert "homeNowcastSimple" in js
    assert "home-nowcast-title" in js
    assert "home-nowcast-text" in js
    assert "home-nowcast-signals" in js
    assert "home-nowcast-signal" in js
    for label in ("Radar", "Traiettoria", "Fulmini", "Distanza"):
        assert f"['{label}'," in js
    assert "${nowcastHtml}\n      ${staleHtml}\n      ${hourlyBlock}\n      ${dayBlock}\n      ${outlookHtml}" in js
    assert '<div class="hourly-strip" aria-label="Previsione oraria, scorrevole" tabindex="0">' in js
    assert "${nowcastHtml}\n        ${outlookHtml}\n        <div class=\"forecast-unavailable\"" in js


def test_home_does_not_render_technical_multi_model_consensus_block():
    js = Path("forecast_dashboard.js").read_text(encoding="utf-8")

    assert "consensusHtml" not in js
    assert "consenso multi-modello 3–48 h" not in js
    assert "modelli indicano pioggia ≥0,5 mm" not in js
    assert "model-values" not in js
    # Il riepilogo sintetico è consentito; non ripristinare il blocco tecnico.
    assert "Tendenza 3–48 h · previsioni dai modelli" in js
    assert "home-model-outlook" in js
    assert "Confronto deterministico fra modelli, non probabilità calibrata" in js


def test_detailed_analysis_keeps_multi_model_technical_section():
    html = Path("index.html").read_text(encoding="utf-8")

    assert "Previsione multi-modello" in html
    assert 'id="models"' in html
    assert 'id="riskNote"' in html
    assert "3–48 h e 2–7+ giorni" in html


def test_missing_radar_ui_does_not_claim_dry_or_repeat_local_rain_status():
    js = Path("forecast_dashboard.js").read_text(encoding="utf-8")
    assert "if (local.status === 'unavailable')" in js
    assert "Osservazioni pioggia non disponibili" in js
    assert "Radar locale attualmente asciutto" not in js
    assert "radarUnknown" in js
    assert "!radarUnknown ? [['Pioggia locale', indicators.pioggia_locale]] : []" in js
    assert ".home-nowcast-signal b{padding-top:2px" in js


def test_model_forecast_visible_without_radar_and_without_invented_probability():
    js = Path("forecast_dashboard.js").read_text(encoding="utf-8")
    assert "function modelOutlookHtml(home)" in js
    assert "outlook.models_count" in js
    assert "outlook.precip_min_mm" in js
    assert "outlook.precip_max_mm" in js
    assert "${nowcastHtml}\n      ${staleHtml}\n      ${hourlyBlock}\n      ${dayBlock}\n      ${outlookHtml}" in js
    assert "home?.stale || !outlook.available" in js
    assert "nessuna probabilità" not in js.lower()


def test_hourly_and_daily_forecast_provenance_is_explicit():
    js = Path("forecast_dashboard.js").read_text(encoding="utf-8")
    assert "PREVISIONE MODELLISTICA" in js
    assert 'aria-label="Previsione oraria, scorrevole"' in js
    assert "Previsione giornaliera · fonte:" in js
    assert "distinta dal consenso orario" in js


def test_nearby_rain_history_ui_is_separate_from_giammoro_observation():
    html = Path("index.html").read_text(encoding="utf-8")
    assert 'id="nearbyStationRain"' in html
    assert "function renderNearbyStationRain(d)" in html
    assert "renderNearbyStationRain(d);" in html
    assert "15 min</th><th>30 min</th><th>60 min" in html
    assert "non misure su Giammoro" in html
    assert "s.name!=='MeteoGiammoro'" in html
    assert "stale?'n/d':fmt(s[key])" in html


def test_nowcast_details_are_always_visible_even_with_signal_chips():
    from pathlib import Path
    js = Path("forecast_dashboard.js").read_text(encoding="utf-8")
    assert "const detailHtml = row.detail" in js
    assert "${detailHtml}" in js
    assert "['Eco debole', indicators.eco_debole]" in js


def test_station_age_browser_updates_without_new_data():
    subprocess.run(["node", "tests/station_age_browser.test.js"], check=True, timeout=15)
