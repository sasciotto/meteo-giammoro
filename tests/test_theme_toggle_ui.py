"""Regression checks for the user-selectable light/dark site theme."""
from pathlib import Path

from site_prepare import transform


def test_theme_control_is_accessible_and_default_light():
    html = Path("index.html").read_text(encoding="utf-8")
    assert 'id="themeToggle"' in html
    assert 'aria-pressed="false"' in html
    assert 'aria-label="Attiva tema scuro"' in html
    assert 'class="theme-toggle-text">Scuro</span>' in html
    assert "localStorage.getItem('meteo-giammoro:theme') === 'dark' ? 'dark' : 'light'" in html
    assert "document.documentElement.dataset.theme" in html


def test_theme_toggle_persists_and_updates_accessibility():
    html = Path("index.html").read_text(encoding="utf-8")
    assert "toggle.setAttribute('aria-pressed', String(dark))" in html
    assert "toggle.setAttribute('aria-label', dark ? 'Attiva tema chiaro' : 'Attiva tema scuro')" in html
    assert "localStorage.setItem(storageKey, dark ? 'dark' : 'light')" in html
    assert "toggle.addEventListener('click'" in html
    assert "color-scheme:dark" in html


def test_dark_theme_covers_main_views_and_weather_alert_severity():
    html = Path("index.html").read_text(encoding="utf-8")
    for selector in (
        'html[data-theme="dark"] body.mode-home',
        'html[data-theme="dark"] .events-hero',
        'html[data-theme="dark"] .solar-main',
        'html[data-theme="dark"] .radar-source-frame-wrap',
        'html[data-theme="dark"] body.mode-home #forecastDetail .hour-cell',
        'html[data-theme="dark"] body.mode-home .home-station-item',
        'html[data-theme="dark"] body.mode-home #homeObservationStrip',
        'html[data-theme="dark"] .home-nowcast.watch',
        'html[data-theme="dark"] .home-nowcast.active',
        'html[data-theme="dark"] .badge.warning',
        'html[data-theme="dark"] .badge.red',
    ):
        assert selector in html
    assert 'class="weather-gust" id="homeGust" hidden' in html
    assert 'id="homeAlertCard"' in html


def test_build_retains_theme_scripts_without_duplicate_controls():
    html = transform(Path("index.html").read_text(encoding="utf-8"))
    assert html.count('id="themeToggle"') == 1
    assert "meteo-giammoro:theme" in html
    assert "homePolishStyles" in html
    assert 'id="homeTemp"' in html
    assert 'id="homeObservationStrip"' in html
    assert 'window.meteoRenderedStamp=nextStamp' in html
