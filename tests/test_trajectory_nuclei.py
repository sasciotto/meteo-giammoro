"""Nowcast trajectory prototype: provenance, temporal truth and accessibility."""
from pathlib import Path
import site_prepare


def test_trajectory_script_in_build_after_verified_radar_view():
    scripts=site_prepare._dashboard_scripts()
    assert scripts.index("radarViewerSection") < scripts.index("trajectoryNucleiSection")
    assert scripts.index("trajectoryNucleiSection") < scripts.index("radarSourcesView")
    page=site_prepare.transform(Path("index.html").read_text(encoding="utf-8"))
    assert "<h2>Radar Meteo Integrato</h2>" in page
    assert "SIMULAZIONE DIDATTICA" in page
    assert "Radar-DPC ufficiale" in page
    assert "trajectoryDemoToggle" in page
    assert "trajectoryFrame" in page


def test_motion_not_assumed_from_one_frame_or_unreliable_tracking():
    js=Path("trajectory_nuclei_ui.js").read_text(encoding="utf-8")
    assert "motion.status==='tracked'" in js
    assert "tr.association?.status==='matched'" in js
    assert "quality==='good'" in js
    assert "history.length>=2" in js
    assert "sourceFresh" in js
    assert "recent(tr.timestamp)" in js
    assert "validated?" in js
    assert "m.motion.approaching===true" in js
    assert "Tendenza verso Giammoro" in js
    assert "In allontanamento" in js
    assert "Si avvicina, ma rotta non diretta" in js
    assert "m.motion.eta_minutes<=180" in js


def test_no_fabricated_radar_frames_new_provider_or_navigation_color():
    js=Path("trajectory_nuclei_ui.js").read_text(encoding="utf-8")
    assert "Non è un’animazione dei fotogrammi radar" in js
    assert "Schema dei centroidi osservati" in js
    assert "DATI INVENTATI" in js
    assert "le proiezioni non sono previsioni autonome" in js
    assert "window.renderTrajectoryNuclei" in js
    assert "fetch(" not in js
    assert "trackPlayback=setInterval" in js  # anima solo centroidi osservati, non inventa frame radar
    assert "window.renderTrajectoryHistory?.()" in js
    assert "OpenStreetMap" in js
    assert "mmsi" not in js.lower()
    assert "document.body.className" not in js


def test_refresh_workflow_and_ci_include_new_module():
    run=Path(".github/workflows/update-weather.yml").read_text(encoding="utf-8")
    ci=Path(".github/workflows/validate-code.yml").read_text(encoding="utf-8")
    assert '      - "trajectory_nuclei_ui.js"' in run
    assert "node --check trajectory_nuclei_ui.js" in ci
    assert "python tests/trajectory_nuclei_browser.py" in ci


def test_original_home_theme_and_maritime_sections_remain_unchanged():
    page=site_prepare.transform(Path("index.html").read_text(encoding="utf-8"))
    assert 'id="homeBtn"' in page
    assert 'id="themeToggle"' in page
    assert "maritimeButton.id='maritimeBtn'" in page
    assert "radarBtn.id='radarBtn'" in page
    assert page.count('id="themeToggle"') == 1



def test_real_replay_uses_geographic_basemap_not_abstract_schematic():
    js=Path("trajectory_history_ui.js").read_text(encoding="utf-8")
    assert "tile.openstreetmap.org" in js
    assert "trajectoryHistoryMap" in js
    assert "L.tileLayer(OSM" in js
    assert "L.polyline(positions" in js
    assert "group.rows.slice(0,index+1)" in js
    assert "punto di riferimento" in js.lower()
    assert "Centro osservato a " in js
    assert "function chart(group,index)" not in js
    assert "Nessuna interpolazione" in js


def test_confirmed_trajectory_requires_three_coherent_observations():
    js = Path("trajectory_nuclei_ui.js").read_text(encoding="utf-8")
    assert "history.length>=3 && number(motion.frames)>=3" in js
    assert "Echi di precipitazione e movimento intorno a Giammoro" in js


def test_radar_experience_uses_current_operational_map_not_duplicated_backend():
    scripts=site_prepare._dashboard_scripts()
    assert scripts.index("trajectoryMapStyles") < scripts.index("Radar Giammoro 2.0: UI only")
    assert scripts.index("radar_experience_ui.js") == -1  # inlined by site_prepare
    assert "window.renderTrajectoryMap=m=>{build(m);originalRender(m);}" in scripts
    assert "setTrajectoryMapFocus" in scripts
    assert "setTrajectoryMapExtent" in scripts
    assert "data-radar2-focus" in scripts
    assert "radar2Summary" in scripts
    assert 'id="radar2Advanced"' not in scripts  # created only for expert render
    assert "automatic_threshold_changes" not in scripts


def test_new_radar_experience_is_not_loaded_on_home_as_new_global_page():
    page=site_prepare.transform(Path("index.html").read_text(encoding="utf-8"))
    assert "Radar Giammoro 2.0: UI only" in page
    assert "document.body.className" not in Path("radar_experience_ui.js").read_text(encoding="utf-8")
    assert "window.renderTrajectoryNuclei" in page
    assert page.count('id="themeToggle"') == 1
