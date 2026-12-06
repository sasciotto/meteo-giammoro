"""AIS quality and license-safe architecture tests (no external network required)."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests
import ais_collector as ais
import site_prepare


NOW = datetime(2026, 12, 6, 1, 15, tzinfo=ZoneInfo("Europe/Rome"))


def vessel(mmsi=247123456, lat=38.25, lon=15.3, age=2,
           source="station:receiver", kind="vessel", msg_type="PositionReport"):
    return {
        "type":"Feature", "id":mmsi,
        "geometry":{"type":"Point","coordinates":[lon,lat]},
        "properties":{
            "mmsi":mmsi, "kind":kind, "msg_type":msg_type,
            "source":source,
            "seen":(NOW.astimezone(timezone.utc)-timedelta(minutes=age)).isoformat(),
            "name":"Test AIS",
        }
    }


def test_recent_volunteer_positions_only():
    assert ais.valid_volunteer_feature(vessel(), NOW)
    assert ais.volunteer_source("station:abc")
    assert ais.volunteer_source("udp:abc")
    assert not ais.volunteer_source("aishub")
    assert not ais.volunteer_source("aisstream")


def test_stale_future_wrong_kind_static_or_other_area_are_withheld():
    assert not ais.valid_volunteer_feature(vessel(age=31), NOW)
    assert not ais.valid_volunteer_feature(vessel(age=-6), NOW)
    assert not ais.valid_volunteer_feature(vessel(lat=41), NOW)
    assert not ais.valid_volunteer_feature(vessel(source="aishub"), NOW)
    assert not ais.valid_volunteer_feature(vessel(source="aisstream"), NOW)
    assert not ais.valid_volunteer_feature(vessel(kind="aton"), NOW)
    assert not ais.valid_volunteer_feature(vessel(msg_type="StaticDataReport"), NOW)
    assert not ais.valid_volunteer_feature(vessel(mmsi=1234), NOW)
    no_time=vessel()
    del no_time["properties"]["seen"]
    assert not ais.valid_volunteer_feature(no_time, NOW)


def test_collection_counts_only_volunteers_without_publishing_raw_coordinates():
    class Response:
        def raise_for_status(self): pass
        def json(self):
            return {"type":"FeatureCollection","features":[
                vessel(), vessel(age=1), vessel(mmsi=247333888),
                vessel(mmsi=247333999,source="aishub"),
                vessel(mmsi=247444888,source="aisstream"),
                vessel(mmsi=247555888,age=50),
            ]}
    def get(url,params,headers,timeout):
        assert url == ais.URL
        assert params["max_age"]=="30m"
        assert params["bbox"] == "38.07,15.07,38.52,15.61"
        assert "MeteoGiammoro" in headers["User-Agent"]
        return Response()
    result=ais.collect(now=NOW,get=get)
    assert result["status"]=="ok"
    assert result["coverage"]=="observed"
    assert result["recent_count"]==2
    assert result["excluded_other_sources"]==2
    assert "vessels" not in result
    assert "latitude" not in str(result) and "longitude" not in str(result)


def test_empty_feed_is_not_proof_of_no_vessels():
    class Response:
        def raise_for_status(self): pass
        def json(self): return {"type":"FeatureCollection","features":[]}
    result=ais.collect(now=NOW,get=lambda *a,**k:Response())
    assert result["status"]=="no_recent_positions"
    assert result["coverage"]=="unverified"
    assert result["recent_count"] == 0


def test_transport_errors_are_isolated():
    def failed(*args,**kwargs): raise requests.Timeout("unreachable")
    data={"meta":{"schema_version":"2.1"}}
    ais.apply(data,now=NOW,get=failed)
    assert data["meta"]["schema_version"]=="2.1"
    assert data["tools_ais"]["status"]=="unavailable"
    assert data["tools_ais"]["recent_count"] is None
    assert "vessels" not in data["tools_ais"]


def test_site_uses_direct_browser_fetch_and_volunteer_allowlist():
    built=site_prepare.transform(Path("index.html").read_text(encoding="utf-8"))
    script=Path("tools_ui.js").read_text(encoding="utf-8")
    ais_ui=Path("ais_ui.js").read_text(encoding="utf-8")
    workflow=Path(".github/workflows/update-weather.yml").read_text(encoding="utf-8")
    assert "window.renderAisPanel" in built
    assert "aisStyles" in built
    observatory=Path("maritime_observatory_ui.js").read_text(encoding="utf-8")
    assert "['ais','Navi AIS']" not in script
    assert 'id="toolsAisResult"' not in script
    assert "window.renderAisPanel?.(latest)" not in script
    assert 'id="toolsAisResult"' in observatory
    assert "window.renderAisPanel?.(lastData||{})" in observatory
    assert "ais.openwaters.io/v1/vessels" in ais_ui
    assert "permittedSource" in ais_ui
    assert "station:" in ais_ui and "aisstream" in ais_ui.lower()
    assert "python ais_collector.py --data data.json" in workflow
    assert '"ais_collector.py"' in workflow
    assert '"ais_ui.js"' in workflow
    assert 'id="themeToggle"' in built
