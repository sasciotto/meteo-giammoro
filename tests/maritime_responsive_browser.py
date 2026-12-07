#!/usr/bin/env python3
"""Real Chromium responsive smoke for the METEO maritime dashboard.

The data and AIS positions in this test are SYNTHETIC, used only inside a
temporary local HTTP server. No test observations are committed or published.
Screenshots are CI artifacts, not screenshots of live maritime traffic.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import site_prepare
OUT = ROOT / "ui-smoke"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def fixture(root: Path) -> None:
    html = site_prepare.transform((ROOT / "index.html").read_text(encoding="utf-8"))
    (root / "index.html").write_text(html, encoding="utf-8")
    shutil.copyfile(ROOT / "forecast_dashboard.js", root / "forecast_dashboard.js")
    now = datetime.now(timezone.utc)
    hour = now.replace(minute=0, second=0, microsecond=0)
    data = json.loads((ROOT / "data.json").read_text(encoding="utf-8"))
    data.setdefault("meta", {})["last_check_iso"] = now.isoformat()
    data["tools_ais"] = {
        "schema_version": "1.1", "status": "ok",
        "retrieved_at": now.isoformat(), "recent_count": 2,
    }
    data["tools_meteogram"] = {
        "available": True, "is_previous_forecast": False,
        "generated_at": now.isoformat(),
        "hours": [{"time": hour.isoformat(), "wind_kmh": 13.2,
                   "gust_kmh": 20.1, "wind_direction": 310, "model_count": 4}],
    }
    data["tools_marine"] = {
        "status": "ok", "retrieved_at": now.isoformat(),
        "hours": [{"time": hour.isoformat(), "wave_height": 0.6,
                   "wave_period": 4.1, "wave_direction": 280}],
    }
    (root / "data.json").write_text(json.dumps(data), encoding="utf-8")
    at = (now - timedelta(minutes=3)).isoformat()
    issued = (now - timedelta(minutes=4)).isoformat()
    history = {
        "schema_version": "1.0", "updated_at": now.isoformat(),
        "records": [
            {
                "at": at, "status": "ok", "count": 2,
                "weather": {
                    "wind": {
                        "issued_at": issued, "valid_at": hour.isoformat(),
                        "speed_kmh": 13.2, "gust_kmh": 20.1, "models": 4,
                    },
                    "sea": {
                        "issued_at": issued, "valid_at": hour.isoformat(),
                        "wave_height_m": 0.6, "wave_period_s": 4.1,
                    },
                },
            }
        ],
    }
    (root / "ais_history.json").write_text(json.dumps(history), encoding="utf-8")


# Stub only the tile renderer (not the AIS pipeline); prevents flaky third-party
# dependency loading in CI and permits deterministic map viewport checks.
LEAFLET_STUB = """
window.L = {
  map(node) {
    node.dataset.mapInitialized = 'true';
    return {
      setView() {return this;}, fitBounds(){return this;},
      invalidateSize(){return this;}, remove(){}
    };
  },
  tileLayer() {return {addTo(){return this;}};},
  circleMarker() {return {addTo(){return this;},bindPopup(){return this;}};},
  rectangle() {return {addTo(){return this;}};},
  polyline() {return {addTo(){return this;},bindPopup(){return this;}};},
  layerGroup() {return {addTo(){return this;},clearLayers(){return this;}};},
  imageOverlay() {return {addTo(){return this;},on(){return this;}};}
};
"""


def metrics(page, label):
    result = page.evaluate("""() => {
      const q = s => document.querySelector(s);
      const rect = el => {
        const r = el.getBoundingClientRect();
        return {x:r.x,y:r.y,right:r.right,width:r.width,height:r.height};
      };
      const nav = [...document.querySelectorAll('.mode-switch .mode-btn')];
      const isVisible = el => {
        const style = getComputedStyle(el);
        return style.display !== 'none' && style.visibility !== 'hidden';
      };
      return {
        width:innerWidth, scrollWidth:document.documentElement.scrollWidth,
        bodyWidth:document.body.scrollWidth,
        nav:nav.filter(isVisible).map(el=>({name:el.getAttribute('aria-label')||el.textContent,
          ...rect(el)})),
        navbar:rect(q('.navbar')), switcher:rect(q('.mode-switch')),
        monitor:rect(q('#maritimeHealth')),
        healthCards:q('#maritimeHealth').querySelectorAll('.maritime-health-card').length,
        map:rect(q('#toolsAisMap')),
        dock:rect(q('#maritimeAisDock')),
        theme:document.documentElement.getAttribute('data-theme')||'light',
        view:document.body.className,
        boxes: ['.wrap','#maritimeView','.maritime-title','.maritime-jump','#maritimeHealth',
          '#maritimeAisDock','.tools-card','#toolsAisResult','#toolsAisHistoryResult',
          '#toolsAisMeteoResult','.ais-history','.ais-meteo','.ais-meteo-grid',
          '.ais-history-chartwrap','.ais-meteo-chartbox','.ais-list'].map(sel=>{
            const el=document.querySelector(sel);
            if(!el)return {sel,missing:true};
            const r=el.getBoundingClientRect();
            return {sel,width:Math.round(r.width),scrollWidth:el.scrollWidth,
              clientWidth:el.clientWidth,overflowX:getComputedStyle(el).overflowX};
          }),
        overruns: [...document.querySelectorAll('body *')].filter(el=>{
          const s=getComputedStyle(el);
          return el.scrollWidth>el.clientWidth+8&&s.overflowX==='visible'
            &&s.display!=='none'&&el.clientWidth>0;
        }).slice(-30).map(el=>({
          id:el.id,cls:String(el.className).slice(0,70),
          tag:el.tagName,client:el.clientWidth,scroll:el.scrollWidth,
          parent:el.parentElement?.id||String(el.parentElement?.className).slice(0,60)
        })),
        beyond: [...document.querySelectorAll('body *')].filter(el=>{
          const r=el.getBoundingClientRect(),s=getComputedStyle(el);
          return r.width>0&&r.right>innerWidth+3&&s.display!=='none'&&s.visibility!=='hidden';
        }).slice(0,40).map(el=>{
          const r=el.getBoundingClientRect(),p=el.parentElement;
          return {id:el.id,tag:el.tagName,cls:String(el.className).slice(0,80),
            x:Math.round(r.x),right:Math.round(r.right),width:Math.round(r.width),
            parent:p?.id||String(p?.className).slice(0,60),
            overflowX:getComputedStyle(el).overflowX};
        })
      };
    }""")
    print("BROWSER", label, json.dumps(result, ensure_ascii=False))
    assert result["scrollWidth"] <= result["width"] + 3, (
        f"{label}: unwanted page horizontal overflow {result['scrollWidth']}>{result['width']}"
    )
    assert result["healthCards"] == 5, f"{label}: missing reliability cards"
    assert result["map"]["width"] > 180 and result["map"]["height"] >= 300
    assert result["map"]["x"] >= -2 and result["map"]["right"] <= result["width"]+2
    assert result["monitor"]["x"] >= -2 and result["monitor"]["right"] <= result["width"]+2
    for button in result["nav"]:
        assert button["x"] >= -2 and button["right"] <= result["width"]+2, (
            f"{label}: navigation button outside the viewport: {button}"
        )
        assert button["height"] >= 36, f"{label}: button too short"
    return result


def ais_fixture() -> dict:
    now=datetime.now(timezone.utc).isoformat()
    def vessel(mmsi, name, ship_type, lon, lat):
        return {
            "type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon,lat]},
            "properties": {
                "mmsi": mmsi, "name": name, "source": "station:ci-test",
                "kind": "vessel", "msg_type": "PositionReport",
                "seen": now, "type": ship_type,
                "sog": 7.5, "cog": 95.0,
            },
        }
    return {
        "type":"FeatureCollection",
        "features":[
            vessel("247000001","TRAGHETTO TEST — DATI SIMULATI",60,15.28,38.24),
            vessel("247000002","NAVE TEST — DATI SIMULATI",70,15.36,38.25),
        ],
    }


def browser_checks(server: ThreadingHTTPServer):
    OUT.mkdir(exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for label,width,height in [
            ("desktop",1440,900),
            ("smartphone",390,844),
            ("compact",320,720),
        ]:
            context=browser.new_context(
                viewport={"width":width,"height":height},
                device_scale_factor=1,locale="it-IT",color_scheme="light",
            )
            # General block first; the specific AIS fixture must win precedence.
            context.route("https://**/*",lambda route:route.abort())
            context.route("https://ais.openwaters.io/**",
                          lambda route: route.fulfill(status=200,content_type="application/json",
                                                      body=json.dumps(ais_fixture())))
            page=context.new_page()
            page.add_init_script(LEAFLET_STUB)
            page.goto(f"http://127.0.0.1:{server.server_port}/",wait_until="domcontentloaded")
            page.locator("#maritimeBtn").click()
            page.wait_for_function(
                "() => document.querySelectorAll('#maritimeHealth .maritime-health-card').length === 5"
                " && document.querySelector('#toolsAisMap')?.getBoundingClientRect().height > 0",
                timeout=20000,
            )
            page.wait_for_function(
                "() => document.querySelector('#toolsAisHistoryResult')?.textContent?.includes('Storico')",
                timeout=20000,
            )
            page.wait_for_function(
                "() => window.getMaritimeAisStatus?.().count === 2",
                timeout=20000,
            )
            assert page.locator("#toolsAisResult").inner_text().count("DATI SIMULATI") >= 2
            page.wait_for_function(
                "() => ['initialized','ready'].includes(window.getMaritimeMapStatus?.().status)",
                timeout=20000,
            )
            assert page.locator(
                '#maritimeHealth [data-ais-map-status="initialized"]'
            ).count()==1, "The stub Leaflet map must not assert that tiles are loaded"

            assert page.locator("#homeObservationStrip").is_hidden(), (
                "The home-only observation strip must not leak into Maritime view"
            )
            values=metrics(page,label+"-light")
            assert values["view"]=="mode-maritime"
            assert page.locator("#maritimeAisDock #toolsAisResult").count()==1
            if width <= 650:
                assert page.locator(".maritime-nav-short").is_visible()
                assert not page.locator(".maritime-nav-long").is_visible()
            page.screenshot(path=str(OUT/f"{label}-light.png"),full_page=True)

            page.locator("#themeToggle").click()
            page.wait_for_function(
                "() => document.documentElement.getAttribute('data-theme') === 'dark'",
                timeout=5000,
            )
            values=metrics(page,label+"-dark")
            assert values["theme"]=="dark"
            page.screenshot(path=str(OUT/f"{label}-dark.png"),full_page=False)

            page.locator("#toolsBtn").click()
            assert page.locator("#toolsTab-ais").count()==0
            assert page.locator("#toolsPanel-ais").count()==0
            assert page.locator("#toolsAisResult").count()==1
            assert page.locator("#maritimeAisDock #toolsAisResult").count()==1
            page.locator("#toolsTab-wind").click()
            assert page.locator("#toolsPanel-wind").is_visible()
            page.locator("#maritimeBtn").click()
            assert page.locator("#maritimeAisDock #toolsAisResult").count()==1
            assert page.locator("#toolsAisHistoryResult").count()==1
            page.locator("#homeBtn").click()
            homeinfo=page.evaluate("""() => {
              const x=document.getElementById('homeObservationStrip');
              const css=getComputedStyle(x);
              return {mode:document.body.className,display:css.display,
                visibility:css.visibility,html:x.innerHTML.slice(0,200),
                ancestor:x.parentElement?.className,rect:x.getBoundingClientRect().toJSON()};
            }""")
            assert page.locator("#homeObservationStrip").is_visible(), (
                "Home observation strip hidden after Maritime navigation: "+str(homeinfo)
            )
            context.close()
        browser.close()


def main():
    with tempfile.TemporaryDirectory(prefix="meteo-browser-") as tmp:
        root=Path(tmp)
        fixture(root)
        handler=partial(QuietHandler,directory=str(root))
        server=ThreadingHTTPServer(("127.0.0.1",0),handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            browser_checks(server)
        finally:
            server.shutdown()
            server.server_close()
    print("Responsive smoke: 1440 / 390 / 320 px, light/dark, AIS panel sharing and no overflow passed")


if __name__=="__main__":
    main()
