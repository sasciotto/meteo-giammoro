"""White-dashboard visual refinement: no weather-logic or coastline changes."""
from pathlib import Path

from site_prepare import transform


def test_white_layout_remains_and_hero_is_text_only():
    html = Path("index.html").read_text(encoding="utf-8")
    js = Path("home_polish_ui.js").read_text(encoding="utf-8")
    assert '<header class="hero"><div><h1>Meteo Giammoro</h1></div>' in html
    assert '2026-11-29: restrained, mobile-first legibility pass' in js
    assert 'body.mode-home{background:#edf3f6;color:#142b40}' in js
    assert "url(coast" not in js.lower()


def test_metrics_keep_two_columns_on_normal_phones():
    js = Path("home_polish_ui.js").read_text(encoding="utf-8")
    assert '@media(max-width:760px)' in js
    assert '@media(max-width:440px)' in js
    assert '@media(max-width:330px)' in js
    assert 'body.mode-home .quick-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))' in js
    assert 'body.mode-home .quick-grid{grid-template-columns:1fr}' in js


def test_nowcast_and_forecast_keep_accessible_mobile_cards():
    js = Path("home_polish_ui.js").read_text(encoding="utf-8")
    assert 'body.mode-home #forecastDetail .home-nowcast-signals{grid-template-columns:1fr}' in js
    assert 'body.mode-home #forecastDetail .hourly-strip{grid-auto-columns:minmax(125px,65vw)' in js
    assert 'body.mode-home #forecastDetail .day-grid{grid-template-columns:1fr}' in js
    assert 'body.mode-home .home-stations-grid{grid-template-columns:1fr}' in js


def test_no_change_to_single_weather_data_pipeline():
    html = transform(Path("index.html").read_text(encoding="utf-8"))
    assert 'id="homeHumidity"' in html
    assert 'id="homeGust" hidden' in html
    assert 'id="homeObservationStrip"' in html
    assert 'forecast_dashboard.js' in html
    assert 'homePolishStyles' in html


def test_second_mobile_polish_preserves_white_theme_and_warning_semantics():
    js = Path("home_polish_ui.js").read_text(encoding="utf-8")
    assert "White mobile tune P2: density and accessibility" in js
    assert "body.mode-home{background:#edf3f6;color:#142b40}" in js
    assert "body.mode-home .weather-gust.strong" in js
    assert "body.mode-home .weather-gust.strong,body.mode-home .weather-gust.severe" in js
    assert "body.mode-home :is(.mode-btn,.home-forecast-action,.home-alert-link):focus-visible" in js


def test_second_mobile_polish_keeps_metrics_visible_and_prevents_overflow():
    js = Path("home_polish_ui.js").read_text(encoding="utf-8")
    assert "@media(min-width:441px) and (max-width:760px)" in js
    assert "@media(max-width:365px) and (min-width:331px)" in js
    assert "body.mode-home .quick-grid{grid-template-columns:repeat(2,minmax(0,1fr));gap:6px}" in js
    assert "body.mode-home .quick .wind-text{min-width:0;overflow-wrap:anywhere}" in js
    assert "body.mode-home #forecastDetail .forecast-block-heading{align-items:flex-start;flex-wrap:wrap;gap:7px}" in js
    assert "body.mode-home .home-alert-title{font-size:16px;line-height:1.3}" in js
