"""AIS integration: safe freshness, deduplication and frontend build wiring."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from websocket import WebSocketTimeoutException

import ais_collector as ais
import site_prepare


NOW = datetime(2026, 12, 6, 1, 15, tzinfo=ZoneInfo("Europe/Rome"))


def position(*, mmsi=247123456, lat=38.25, lon=15.3, age=2,
             name="NAVE TEST", message_type="PositionReport", speed=8.5):
    return {
        "MessageType": message_type,
        "MetaData": {
            "MMSI": mmsi, "latitude": lat, "longitude": lon, "ShipName": name,
            "ShipType": 60,
            "time_utc": (NOW.astimezone(timezone.utc)-timedelta(minutes=age)).isoformat(),
        },
        "Message": {message_type: {"Sog": speed, "Cog": 74.4}},
    }


def test_valid_position_preserves_time_type_and_speed():
    vessel = ais.parse_position(position(), NOW)
    assert vessel["mmsi"] == "247123456"
    assert vessel["name"] == "NAVE TEST"
    assert vessel["type_label"] == "Passeggeri / traghetto"
    assert vessel["speed_kn"] == 8.5
    assert vessel["course_deg"] == 74.4
    assert vessel["position_time"].endswith("Z")


def test_rejects_missing_stale_future_or_out_of_area_position():
    assert ais.parse_position(position(age=31), NOW) is None
    assert ais.parse_position(position(age=-6), NOW) is None
    assert ais.parse_position(position(lat=40), NOW) is None
    assert ais.parse_position(position(mmsi=1234), NOW) is None
    assert ais.parse_position(position(message_type="ShipStaticData"), NOW) is None
    no_time = position()
    del no_time["MetaData"]["time_utc"]
    assert ais.parse_position(no_time, NOW) is None


def test_missing_speed_does_not_become_zero():
    row = position(speed=1023)
    del row["Message"]["PositionReport"]["Cog"]
    ship = ais.parse_position(row, NOW)
    assert ship["speed_kn"] is None
    assert ship["course_deg"] is None


def test_only_newest_report_for_each_mmsi_is_kept():
    class FakeSocket:
        def __init__(self):
            self.messages = [json.dumps(position(age=5)), json.dumps(position(age=1))]
            self.sent = []
        def settimeout(self, value): self.timeout = value
        def send(self, raw): self.sent.append(json.loads(raw))
        def recv(self):
            if self.messages:
                return self.messages.pop(0)
            raise WebSocketTimeoutException("idle")
        def close(self): pass
    fake=FakeSocket()
    result=ais.collect(now=NOW, factory=lambda url, timeout: fake, seconds=.015)
    assert result["status"] == "ok"
    assert len(result["vessels"]) == 1
    assert result["vessels"][0]["position_time"] == ais.parse_position(position(age=1), NOW)["position_time"]
    assert fake.sent[0]["InitialState"] is True
    assert fake.sent[0]["BoundingBoxes"] == [[[38.07,15.07],[38.52,15.61]]]


def test_transport_failure_hides_partial_ship_data():
    class BrokenSocket:
        def settimeout(self, _): pass
        def send(self, _): pass
        def recv(self): raise ConnectionError("broken")
        def close(self): pass
    result=ais.collect(now=NOW,factory=lambda *a,**k: BrokenSocket(),seconds=.01)
    assert result["status"] == "unavailable"
    assert result["vessels"] == []
    assert result["coverage"] == "unverified"


def test_an_empty_feed_is_not_counted_as_confirmed_no_traffic():
    class Empty:
        def settimeout(self, _): pass
        def send(self, _): pass
        def recv(self): raise WebSocketTimeoutException("no new reports")
        def close(self): pass
    result=ais.collect(now=NOW,factory=lambda *a,**k: Empty(),seconds=.01)
    assert result["status"] == "no_recent_positions"
    assert result["coverage"] == "unverified"
    assert result["vessels"] == []


def test_ais_integrates_without_replacing_existing_modules():
    built=site_prepare.transform(Path("index.html").read_text(encoding="utf-8"))
    script=Path("tools_ui.js").read_text(encoding="utf-8")
    ais_ui=Path("ais_ui.js").read_text(encoding="utf-8")
    workflow=Path(".github/workflows/update-weather.yml").read_text(encoding="utf-8")
    assert "window.renderAisPanel" in built
    assert "aisStyles" in built
    assert "['ais','Navi AIS']" in script
    assert 'id="toolsAisResult"' in script
    assert "CC BY 4.0" in ais_ui
    assert "window.renderAisPanel?.(latest)" in script
    assert "python ais_collector.py --data data.json" in workflow
    assert '"ais_collector.py"' in workflow
    assert '"ais_ui.js"' in workflow
    assert "id=\"themeToggle\"" in built
