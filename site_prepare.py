#!/usr/bin/env python3
"""Prepara l'HTML pubblico: una sola pipeline dati e nessuna card duplicata."""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
from pathlib import Path


LEGACY_CARD = re.compile(
    r'<article class="card forecast-card">(?:(?!</article>).)*?'
    r'<div class="k">OGGI E DOMANI</div>(?:(?!</article>).)*?</article>',
    flags=re.S,
)
APPROACH_UI_PATH = Path(__file__).with_name("approaching_cells_ui.js")
QUALITY_UI_PATH = Path(__file__).with_name("analysis_quality_ui.js")
VERIFICATION_HISTORY_UI_PATH = Path(__file__).with_name("verification_history_ui.js")
RADAR_UI_PATH = Path(__file__).with_name("radar_ui.js")
TRAJECTORY_NUCLEI_UI_PATH = Path(__file__).with_name("trajectory_nuclei_ui.js")
TRAJECTORY_MAP_UI_PATH = Path(__file__).with_name("trajectory_map_ui.js")
TRAJECTORY_HISTORY_UI_PATH = Path(__file__).with_name("trajectory_history_ui.js")
RADAR_SOURCES_UI_PATH = Path(__file__).with_name("radar_sources_ui.js")
HOME_POLISH_UI_PATH = Path(__file__).with_name("home_polish_ui.js")
SEISMIC_EVENTS_UI_PATH = Path(__file__).with_name("seismic_events_ui.js")
SOLAR_MONITORING_UI_PATH = Path(__file__).with_name("solar_monitoring_ui.js")
SOLAR_HISTORY_UI_PATH = Path(__file__).with_name("solar_history_ui.js")
AUTO_REFRESH_UI_PATH = Path(__file__).with_name("auto_refresh_ui.js")
AIS_METEO_UI_PATH = Path(__file__).with_name("ais_meteo_ui.js")
AIS_HISTORY_UI_PATH = Path(__file__).with_name("ais_history_ui.js")
AIS_UI_PATH = Path(__file__).with_name("ais_ui.js")
TOOLS_UI_PATH = Path(__file__).with_name("tools_ui.js")
MARITIME_OBSERVATORY_UI_PATH = Path(__file__).with_name("maritime_observatory_ui.js")
SEISMIC_DATA_PATH = Path(__file__).with_name("seismic_events.json")
RADAR_APP_URL = "https://radar.protezionecivile.it/#/pages/dashboard?zoom=6"


def _dashboard_scripts() -> str:
    scripts = ['<script src="forecast_dashboard.js"></script>']
    for path in (
        APPROACH_UI_PATH,
        QUALITY_UI_PATH,
        VERIFICATION_HISTORY_UI_PATH,
        RADAR_UI_PATH,
        TRAJECTORY_NUCLEI_UI_PATH,
        TRAJECTORY_MAP_UI_PATH,
        TRAJECTORY_HISTORY_UI_PATH,
        RADAR_SOURCES_UI_PATH,
        HOME_POLISH_UI_PATH,
        SEISMIC_EVENTS_UI_PATH,
        SOLAR_MONITORING_UI_PATH,
        SOLAR_HISTORY_UI_PATH,
        AUTO_REFRESH_UI_PATH,
        AIS_METEO_UI_PATH,
        AIS_HISTORY_UI_PATH,
        AIS_UI_PATH,
        TOOLS_UI_PATH,
        MARITIME_OBSERVATORY_UI_PATH,
    ):
        if path.exists():
            scripts.append("<script>\n" + path.read_text(encoding="utf-8").strip() + "\n</script>")
    return "\n".join(scripts)


def update_seismic_events() -> None:
    """Aggiorna il dataset INGV senza rendere il deploy meteo dipendente dalla rete sismica."""
    try:
        import seismic_collector

        payload = seismic_collector.collect(SEISMIC_DATA_PATH)
        status = (payload.get("meta") or {}).get("status")
        print(f"Dataset sismico INGV: {status}")
    except Exception as exc:
        print(f"Dataset sismico INGV non aggiornato: {exc}")


def copy_seismic_events(dest_dir: Path) -> None:
    if SEISMIC_DATA_PATH.exists():
        shutil.copy2(SEISMIC_DATA_PATH, dest_dir / SEISMIC_DATA_PATH.name)


def capture_official_radar_snapshot(output: Path) -> bool:
    """Cattura la web app Radar-DPC reale senza rendere il deploy dipendente dal browser."""
    browser = next(
        (path for name in ("google-chrome", "chromium", "chromium-browser") if (path := shutil.which(name))),
        None,
    )
    if not browser:
        return False

    output.parent.mkdir(parents=True, exist_ok=True)
    command = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--disable-dev-shm-usage",
        "--no-sandbox",
        "--hide-scrollbars",
        "--window-size=1400,900",
        "--virtual-time-budget=12000",
        f"--screenshot={output}",
        RADAR_APP_URL,
    ]
    try:
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=40,
            check=False,
        )
        valid = result.returncode == 0 and output.exists() and output.stat().st_size >= 20_000
    except (OSError, subprocess.SubprocessError):
        valid = False

    if not valid:
        output.unlink(missing_ok=True)
    return valid


def transform(html: str) -> str:
    placeholder = '<div id="homeForecastLegacy" hidden><span id="homeForecastTitle"></span><span id="homeForecastText"></span></div>'
    html, count = LEGACY_CARD.subn(placeholder, html, count=1)
    if count:
        html = html.replace('<div class="grid three section">', '<div class="grid two section">', 1)
        html = html.replace(
            '<div class="grid two section">',
            '<div class="grid two section" id="homeSummaryCards">',
            1,
        )

    html = html.replace(
        '<div class="k">Rischio 3–48 h</div>',
        '<div class="k">Tendenza 3–48 h</div>',
        1,
    )
    html = html.replace(
        "const wx=homeWeather(m,d,tr,flashes20);",
        "const wx=d.home_summary?.current||homeWeather(m,d,tr,flashes20);",
        1,
    )
    # Render auxiliary dashboards before committing the timestamp shown.
    # The source has two supported forms (pre/post in-place refresh fix).
    updated_marker = "window.meteoRenderedStamp=nextStamp}).catch(err=>{$('homeDescription').textContent='Dati temporaneamente non disponibili';"
    if updated_marker in html:
        html = html.replace(
            updated_marker,
            "window.renderForecastDashboard?.(d);window.renderSolarMonitoring?.(d);"
            + updated_marker,
            1,
        )
    else:
        html = html.replace(
            "}).catch(err=>{$('homeDescription').textContent='Dati temporaneamente non disponibili';",
            ";window.renderForecastDashboard?.(d);window.renderSolarMonitoring?.(d)}).catch(err=>{$('homeDescription').textContent='Dati temporaneamente non disponibili';",
            1,
        )

    forecast_tag = '<script src="forecast_dashboard.js"></script>'
    if forecast_tag not in html:
        marker = "<script>\nconst $="
        if marker not in html:
            raise RuntimeError("script principale dashboard non trovato")
        html = html.replace(marker, _dashboard_scripts() + "\n" + marker, 1)
    return html


def tester_page(html: str) -> str:
    """Independent, public preview using the exact same live JSON and scripts."""
    normal = transform(html)
    body = '<body class="mode-home"><main class="wrap">'
    if body not in normal:
        raise RuntimeError("tester: markup principale non trovato")
    normal = normal.replace(body,
        '<body class="mode-home" data-tester="true"><main class="wrap">'
        '<aside class="tester-banner" role="note">'
        '<strong>TESTER · Anteprima nuova home</strong>'
        '<span>Versione di prova, con gli stessi dati meteo del sito pubblico.</span>'
        '<a href="index.html">Torna alla pagina ufficiale</a>'
        '</aside>', 1)
    normal = normal.replace('</head>',
        '<meta name="robots" content="noindex,nofollow">'
        '<style>.tester-banner{display:flex;align-items:center;gap:12px;flex-wrap:wrap;'
        'padding:11px 15px;margin-bottom:12px;border:1px solid #9bb9cd;'
        'background:#e8f4fc;color:#163b50;border-radius:12px;font-size:13px}'
        '.tester-banner span{flex:1}.tester-banner a{font-weight:750;color:#145b83}'
        'html[data-theme="dark"] .tester-banner{background:#193648;color:#e5f4fb;'
        'border-color:#5a8399}html[data-theme="dark"] .tester-banner a{color:#b4e9ff}'
        '</style></head>', 1)
    return normal


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--source", default="index.html")
    p.add_argument("--dest", default="_site/index.html")
    args = p.parse_args()
    source = Path(args.source)
    dest = Path(args.dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    update_seismic_events()
    copy_seismic_events(dest.parent)
    source_html = source.read_text(encoding="utf-8")
    dest.write_text(transform(source_html), encoding="utf-8")
    (dest.parent / "tester.html").write_text(tester_page(source_html), encoding="utf-8")
    captured = capture_official_radar_snapshot(dest.parent / "radar-dpc.png")
    print("Screenshot Radar-DPC acquisito" if captured else "Screenshot Radar-DPC non disponibile: uso fallback con link ufficiale")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
