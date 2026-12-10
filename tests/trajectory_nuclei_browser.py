#!/usr/bin/env python3
"""Real Chromium tests for the honest nowcast trajectory prototype.

All positions in this test are simulated and never published as observations.
The live-mode fixture deliberately includes only one radar frame; a motion
arrow or ETA would be a scientific-data integrity regression.
"""
from __future__ import annotations

import json
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from maritime_responsive_browser import QuietHandler, fixture, OUT


def prepare(root: Path) -> None:
    fixture(root)
    file=root/"data.json"
    data=json.loads(file.read_text(encoding="utf-8"))
    stamp=datetime.now(timezone.utc).isoformat()
    single={"track_id":"SRI-TEST-1","timestamp":stamp,"lat":38.13,"lon":15.24,
            "peak_value":2.5,"pixels":28,"distance_km":10.2,"bearing":"SO"}
    data["nowcast_tracking"]={
        "status":"detected","product":"SRI","unit":"mm/h","scan_radius_km":105,
        "timestamp":stamp,"track_id":single["track_id"],
        "tracked_cell":single,"cell":single,
        "candidates":[single,{"lat":38.31,"lon":15.44,"peak_value":1.8,"pixels":8}],
        "track_history":[single],
        "association":{"status":"new_track"},
        "track_quality":{"status":"good"},
        "motion":{"status":"new_cell"},
    }
    file.write_text(json.dumps(data,ensure_ascii=False),encoding="utf-8")
    folder=root/"radar_frames"
    folder.mkdir(exist_ok=True)
    t=datetime.now(timezone.utc).replace(second=0,microsecond=0)
    frames=[]
    for minutes in (20,10,0):
        at=t-timedelta(minutes=minutes)
        ms=int(at.timestamp()*1000)
        frames.append({"time":at.isoformat().replace("+00:00","Z"),
                       "file":f"radar_frames/sri-{ms}.png",
                       "echo_pixels":20,"coverage_fraction":.7})
    (folder/"frames.json").write_text(json.dumps({
        "schema_version":"1.0","status":"ok","product":"SRI","unit":"mm/h",
        "bounds":[37.72,14.67,38.69,15.99],
        "generated_at":t.isoformat(),"frames":frames,
    }),encoding="utf-8")
    # Verified-timestamp synthetic IR fixture for browser tests only.
    infrared=root/"satellite_frames"
    infrared.mkdir(exist_ok=True)
    observed=[]
    for minutes in (20,10):
        at=t-timedelta(minutes=minutes)
        observed.append({"time":at.isoformat().replace("+00:00","Z"),
            "file":f"satellite_frames/ir105-{int(at.timestamp()*1000)}.png",
            "kind":"observed_wms_visualization"})
    (infrared/"frames.json").write_text(json.dumps({
        "schema_version":"1.0","status":"observed","layer":"mtg_fd:ir105_hrfi",
        "bounds":[37.72,14.67,38.69,15.99],
        "frames":observed,"note":"Fixture sintetico browser, non osservazione"
    }),encoding="utf-8")



# Real Leaflet is not downloaded in CI; interactions and overlay identities
# are exercised against a deterministic, browser-executed spatial API stub.
LEAFLET_STUB = """
window.__radarMapUrls=[];
window.__mtgWmsRequests=[];
window.__radarMapMapCount=0;
window.__radarMapRemoved=0;
window.__radarMapBounds=[];
window.L = {
  map(node){
    node.dataset.mapInitialized='true';
    window.__radarMapMapCount++;
    return {
      attributionControl:{addAttribution(){}},
      setView(){return this;},fitBounds(bounds){window.__radarMapBounds.push(bounds);return this;},
      invalidateSize(){},remove(){window.__radarMapRemoved++},
      removeLayer(layer){layer.removed=true}
    };
  },
  tileLayer(){return {addTo(){return this;},on(){return this;}};},
  layerGroup(){return {addTo(){return this;},clearLayers(){return this;}};},
  circleMarker(){return {addTo(){return this;},bindPopup(){return this;}};},
  polyline(){return {addTo(){return this;},bindPopup(){return this;}};},
  imageOverlay(url,bounds,opts){
    window.__radarMapUrls.push({url,bounds,opts});
    return {addTo(){return this;},on(){return this;},removed:false};
  },
};
window.L.tileLayer.wms = (url, opts) => {
  window.__mtgWmsRequests.push({url, opts});
  return {addTo(){return this;}, on(){return this;}};
};
"""

def run():
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="meteo-traj-") as tmp:
        root=Path(tmp)
        prepare(root)
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(QuietHandler,directory=str(root)))
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True)
                for label,width,height in [
                    ("desktop",1440,900),
                    ("phone",390,844),
                    ("compact",320,720),
                ]:
                    context=browser.new_context(
                        viewport={"width":width,"height":height},
                        device_scale_factor=1,locale="it-IT",color_scheme="light",
                    )
                    context.route("https://**/*",lambda route:route.abort())
                    page=context.new_page()
                    page.add_init_script(LEAFLET_STUB)
                    page_errors=[]
                    page.on("pageerror",lambda error:page_errors.append(str(error)))
                    page.goto(f"http://127.0.0.1:{server.server_port}/",
                              wait_until="domcontentloaded")
                    page.wait_for_selector("#trajectoryNucleiSection",state="attached")
                    page.locator("#expertBtn").click()
                    box=page.locator("#trajectoryNucleiSection")
                    assert box.is_visible()
                    assert box.locator("#radar2Top").is_visible()
                    assert box.locator("#radar2Summary").is_visible()
                    assert not box.locator("#radar2Advanced").evaluate("el=>el.open")
                    assert box.locator('[data-radar2-focus="rain"]').get_attribute("aria-pressed")=="true"
                    assert box.locator("#radar2SummaryText").is_visible()
                    assert box.locator("#trajectoryGeoMap").is_visible()
                    # The technical data remain available, but are collapsed in
                    # the public view. Open them to exercise legacy controls.
                    box.locator("#radar2Advanced > summary").click()
                    assert box.locator("#radar2Advanced").evaluate("el=>el.open")
                    assert page.locator("#trajectoryMovement").inner_text().startswith(
                        "Movimento non verificabile"
                    ), "One-frame real observation must not claim validated motion"
                    assert box.locator(".trajectory-cell-marker").count()==2
                    assert "Monitoraggio esteso" in box.locator("#trajectoryExtendedArea").inner_text()
                    assert "settore" in box.locator("#trajectoryExtendedArea").inner_text()
                    assert "Direzione e possibile impatto non verificabili" in box.locator("#trajectoryExtendedArea").inner_text()
                    assert box.locator(".trajectory-vector").count()==0
                    assert "Non stimabile" in box.inner_text()
                    assert box.locator("#trajectoryFrame").is_disabled()
                    assert box.locator(".trajectory-demo-banner").count()==0
                    page.wait_for_function(
                        "() => document.querySelector('#trajectoryGeoMap')?.dataset.mapInitialized==='true' && document.querySelector('#trajectoryRadarFrameLabel')?.textContent.includes('fotogramma 3/3')")
                    assert "SRI osservato" in box.locator("#trajectoryRadarFrameLabel").inner_text()
                    assert box.locator("#trajectoryRadarTimeline").is_enabled()
                    # Radar 2.0: one map, three understandable views and a
                    # 30/105 km extent selector that never modifies alerts.
                    box.locator('[data-radar2-radius="105"]').click()
                    assert box.locator('[data-radar2-radius="105"]').get_attribute("aria-pressed")=="true"
                    assert "105 km" in box.locator("#radar2MapScope").inner_text()
                    assert page.evaluate("window.__radarMapBounds.at(-1)[1][0]-window.__radarMapBounds.at(-1)[0][0]")>1.5
                    box.locator('[data-radar2-radius="30"]').click()
                    assert box.locator('[data-radar2-radius="30"]').get_attribute("aria-pressed")=="true"
                    box.locator('[data-radar2-focus="clouds"]').click()
                    assert box.locator('[data-radar2-focus="clouds"]').get_attribute("aria-pressed")=="true"
                    assert "Nuvole" in box.locator("#radar2SummaryTitle").inner_text()
                    page.wait_for_function("() => document.querySelector('#trajectorySatelliteStatus')?.textContent.includes('MTG')")
                    box.locator('[data-radar2-focus="lightning"]').click()
                    assert box.locator('[data-radar2-focus="lightning"]').get_attribute("aria-pressed")=="true"
                    assert "Fulmini" in box.locator("#radar2SummaryTitle").inner_text()
                    assert box.locator("#trajectoryUnifiedPlay").is_disabled(), "No geolocated historical lightning frames"
                    assert "nessuna posizione" in box.locator("#trajectoryLiveLegend").inner_text()
                    box.locator('[data-radar2-focus="rain"]').click()
                    assert box.locator("#trajectoryUnifiedPlay").is_enabled()
                    assert "SRI osservato" in box.locator("#trajectoryRadarFrameLabel").inner_text()
                    box.locator("#radar2Other").click()
                    assert box.locator("#radar2More").is_visible()
                    assert box.locator("#radar2Other").get_attribute("aria-expanded")=="true"
                    box.locator('[data-radar2-integrated="wind"]').click()
                    assert box.locator('[data-radar2-integrated="wind"]').get_attribute("aria-pressed")=="true"
                    box.locator('[data-radar2-integrated="wind"]').click()
                    box.locator("#radar2Other").click()
                    assert not box.locator("#radar2More").is_visible()
                    assert box.locator("#radar2Advanced").evaluate("el=>el.open")

                    assert page.evaluate("window.__radarMapUrls.length")>=1
                    assert box.locator("#trajectoryTechnicalDetails").is_visible()
                    assert not box.locator("#trajectoryTechnicalDetails").evaluate("el=>el.open")
                    assert not box.locator("#trajectoryQualityDetails").evaluate("el=>el.open")
                    assert box.locator("#trajectoryLiveLegend").is_visible()
                    assert "Giammoro" in box.locator("#trajectoryLiveLegend").inner_text()
                    assert "Precipitazione SRI osservata" in box.locator("#trajectoryLiveLegend").inner_text()
                    assert box.locator("#trajectoryIntensityLegend").is_visible()
                    box.locator("#trajectoryTechnicalDetails summary").click()
                    assert box.locator("#trajectoryRadarControls").is_visible()
                    page.wait_for_function(
                        "() => document.querySelector('#trajectoryUnifiedSources')?.textContent.includes('MTG IR:')"
                    )
                    assert box.locator("#trajectoryUnifiedTimeline").is_visible()
                    assert box.locator("#trajectoryUnifiedSlider").is_enabled()
                    assert box.locator("#trajectoryUnifiedPlay").is_enabled()
                    assert "Radar Meteo Integrato" in box.locator("header.trajectory-head").inner_text()
                    assert box.locator("#trajectoryIntegratedLayers").is_visible()
                    assert box.locator('[data-integrated-layer="nuclei"]').get_attribute("aria-pressed")=="true"
                    box.locator('[data-integrated-layer="nuclei"]').click()
                    assert box.locator('[data-integrated-layer="nuclei"]').get_attribute("aria-pressed")=="false"
                    box.locator('[data-integrated-layer="nuclei"]').click()
                    assert box.locator('[data-integrated-layer="nuclei"]').get_attribute("aria-pressed")=="true"
                    assert box.locator('[data-integrated-layer="lightning"]').get_attribute("aria-pressed")=="true"
                    box.locator('[data-integrated-layer="lightning"]').click()
                    assert "Fulmini: livello nascosto" in box.locator("#trajectoryIntegratedInfo").inner_text()
                    box.locator('[data-integrated-layer="lightning"]').click()
                    box.locator('[data-integrated-layer="wind"]').click()
                    assert "Vento territoriale" in box.locator("#trajectoryIntegratedInfo").inner_text()
                    box.locator('[data-integrated-layer="stations"]').click()
                    assert "Stazioni disponibili:" in box.locator("#trajectoryIntegratedInfo").inner_text()
                    assert "nessun punto sulla mappa" in box.locator("#trajectoryIntegratedInfo").inner_text()
                    # Radar and centroid timelines are deliberately independent.
                    box.locator("#trajectoryRadarTimeline").evaluate("""el=>{
                      el.value='0';el.dispatchEvent(new Event('input',{bubbles:true}));
                    }""")
                    assert "fotogramma 1/3" in box.locator("#trajectoryRadarFrameLabel").inner_text()
                    assert "SRI osservato" in box.locator("#trajectoryRadarFrameLabel").inner_text()
                    box.locator("#trajectoryRadarToggle").click()
                    assert "Radar: nascosto" in box.inner_text()
                    box.locator("#trajectoryRadarToggle").click()
                    assert "Radar: visibile" in box.inner_text()

                    # Select a shared historical time. A synthetic IR frame is
                    # present only at -20 and -10 min, not at the newest SRI scan.
                    box.locator("#trajectoryUnifiedSlider").evaluate("""el=>{
                      el.value='1';el.dispatchEvent(new Event('input',{bubbles:true}));
                    }""")
                    page.wait_for_function(
                        "() => document.querySelector('#trajectoryUnifiedSources')?.textContent.includes('MTG IR:') && "
                        "!document.querySelector('#trajectoryUnifiedSources')?.textContent.includes('MTG IR: non disponibile all’istante')"
                    )
                    box.locator('[data-satellite-view="infrared"]').click()
                    assert "timestamp WMS" in box.locator("#trajectorySatelliteStatus").inner_text()
                    assert box.locator("#trajectoryUnifiedCompare").is_enabled()
                    box.locator("#trajectoryUnifiedCompare").click()
                    assert box.locator("#trajectoryUnifiedCompare").get_attribute("aria-pressed")=="true"
                    assert "CONFRONTO SRI" in page.evaluate("window.__radarMapUrls.at(-1).opts.alt")
                    # An unmatched newest radar frame must not retain an older IR
                    # overlay or present it as a simultaneous observation.
                    box.locator("#trajectoryUnifiedSlider").evaluate("""el=>{
                      el.value='2';el.dispatchEvent(new Event('input',{bubbles:true}));
                    }""")
                    assert box.locator("#trajectoryUnifiedCompare").is_disabled()
                    assert not box.locator(".radar2-sources").evaluate("el=>el.open")
                    box.locator(".radar2-sources > summary").click()
                    assert "non disponibile all’istante" in box.locator("#trajectoryUnifiedSources").inner_text()
                    assert "nessuna osservazione" in box.locator("#trajectoryRadarFrameLabel").inner_text().lower() or "non disponibile" in box.locator("#trajectoryRadarFrameLabel").inner_text().lower()
                    assert not box.locator("#trajectoryIntensityLegend").is_visible()
                    box.locator('[data-satellite-view="radar"]').click()
                    # MTG cloud imagery must be from official WMS; its unverified
                    # timestamps are not entered into the shared observation timeline.
                    box.locator('[data-satellite-view="cloudtype"]').click()
                    assert "SATELLITE MTG" in box.locator("#trajectoryRadarFrameLabel").inner_text()
                    assert "non verificat" in box.locator("#trajectorySatelliteStatus").inner_text().lower()
                    assert page.evaluate("window.__mtgWmsRequests.length")>=1
                    assert page.evaluate("window.__mtgWmsRequests.at(-1).opts.layers")=="mtg_fd:rgb_cloudtype"
                    assert box.locator('[data-satellite-view="cloudtype"]').get_attribute("aria-pressed")=="true"
                    box.locator('[data-satellite-view="geocolour"]').click()
                    assert page.evaluate("window.__mtgWmsRequests.at(-1).opts.layers")=="mtg_fd:rgb_geocolour"
                    box.locator('[data-satellite-view="radar"]').click()
                    assert "SRI osservato" in box.locator("#trajectoryRadarFrameLabel").inner_text()

                    box.locator("#trajectoryDemoToggle").click()
                    assert box.locator('[data-satellite-view="cloudtype"]').is_disabled()
                    assert box.locator(".trajectory-demo-banner").is_visible(), (
                        "Demo state/render error: "+str(page_errors)+
                        " / text="+box.inner_text()[:1000]
                    )
                    assert "DATI INVENTATI" in box.inner_text()
                    assert "fotogrammi radar reali nascosti" in box.inner_text()
                    assert box.locator("#trajectoryRadarPlay").is_disabled()
                    assert box.locator(".trajectory-vector").count()==1
                    assert "verso NE" in page.locator("#trajectoryMovement").inner_text()
                    assert "12 min" in box.inner_text()
                    assert box.locator(".trajectory-history-point").count()==3
                    assert box.locator("#trajectoryFrame").is_enabled()

                    box.locator("#trajectoryPrev").click()
                    assert box.locator(".trajectory-vector").count()==0, (
                        "Past frames cannot have a projection arrow")
                    assert "Osservazione passata" in box.inner_text()
                    box.locator("#trajectoryNext").click()
                    assert box.locator(".trajectory-vector").count()==1

                    box.locator('[data-trajectory-select="1"]').click()
                    assert box.locator(".trajectory-vector").count()==0
                    assert "Nucleo secondario" in box.inner_text()
                    box.locator('[data-trajectory-select="0"]').click()
                    assert box.locator(".trajectory-vector").count()==1

                    page.screenshot(path=str(OUT/f"trajectory-{label}-light.png"),full_page=True)
                    page.locator("#themeToggle").click()
                    page.wait_for_function(
                        "() => document.documentElement.dataset.theme === 'dark'")
                    assert box.locator(".trajectory-svg").is_visible()
                    page.screenshot(path=str(OUT/f"trajectory-{label}-dark.png"),full_page=False)

                    box.locator("#trajectoryDemoToggle").click()
                    assert box.locator(".trajectory-demo-banner").count()==0
                    assert box.locator(".trajectory-vector").count()==0
                    assert "non verificabile" in box.inner_text().lower()
                    assert page.locator("#radarViewerSection").count()==1
                    # A second, real-mode synthetic fixture tests a *verified*
                    # movement away from Giammoro with no false impact ETA.
                    page.evaluate("""() => {
                      const now=new Date();
                      const ts=offset=>new Date(now.getTime()-offset*60000).toISOString();
                      const id='TEST-ALLONTANAMENTO';
                      const history=[
                        {track_id:id,timestamp:ts(30),lat:38.106,lon:15.413,peak_value:2.7},
                        {track_id:id,timestamp:ts(15),lat:38.099,lon:15.470,peak_value:2.5},
                        {track_id:id,timestamp:ts(0),lat:38.087,lon:15.507,peak_value:3.1}
                      ];
                      const current={...history[2],distance_km:20.9,bearing:'SE'};
                      window.renderTrajectoryNuclei({
                        meta:{last_check_iso:ts(0)},
                        nowcast_tracking:{status:'detected',product:'SRI',unit:'mm/h',
                          timestamp:ts(0),track_id:id,tracked_cell:current,candidates:[current],
                          track_history:history,association:{status:'matched'},
                          track_quality:{status:'good'},
                          motion:{status:'tracked',frames:3,direction_deg:105,speed_kmh:17,
                            approach_rate_kmh:-16,approaching:false,eta_minutes:null}
                        }
                      });
                    }""")
                    assert "In allontanamento" in page.locator("#trajectoryMovement").inner_text()
                    assert "Tendenza verso Giammoro" in box.inner_text()
                    assert "Non stimabile" in box.inner_text()
                    assert box.locator(".trajectory-vector").count()==1
                    result=page.evaluate("""() => ({
                      viewport:innerWidth, scroll:document.documentElement.scrollWidth,
                      panel:document.querySelector('#trajectoryNucleiSection').getBoundingClientRect().toJSON(),
                      svg:document.querySelector('.trajectory-svg').getBoundingClientRect().toJSON(),
                      offenders:[...document.querySelectorAll('body *')].filter(el=>{
                        const r=el.getBoundingClientRect(),s=getComputedStyle(el);
                        return r.width>0&&r.right>innerWidth+3&&s.display!=='none'&&
                          s.visibility!=='hidden';
                      }).slice(0,20).map(el=>{
                        const r=el.getBoundingClientRect();
                        return {node:el.tagName,cls:String(el.className).slice(0,50),
                          x:r.x,right:r.right,width:r.width,parent:el.parentElement?.id};
                      })
                    })""")
                    print("TRAJECTORY",label,json.dumps(result,ensure_ascii=False))
                    assert result["scroll"] <= result["viewport"]+3
                    assert result["panel"]["right"] <= result["viewport"]+2
                    assert result["svg"]["width"] > 170
                    context.close()
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
    print("Trajectory nuclei: real data no extrapolation; simulation-only arrow/ETA; historical controls; 1440/390/320 px, light/dark passed")


if __name__=="__main__":
    run()
