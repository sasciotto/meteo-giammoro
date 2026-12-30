from datetime import datetime, timezone
import json

import numpy as np
import pytest
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds

import collector
import lightning_mtg_li as li
import nowcast_engine
import observation_guard as guard
import runtime_quality
from verification_engine_v2 import observation

NOW = datetime(2026, 12, 27, 19, 20, tzinfo=timezone.utc)
MS = int(NOW.timestamp() * 1000) - 600000


@pytest.mark.parametrize("product,key", [
    ("SRI", "SRI/27-12-2026-19-10.tif"),
    ("SRT1", "SRT1/27-12-2026-19-10.tif"),
    ("VMI", "VMI/27-12-2026-19-10.tif"),
    ("IR_108", "IR_108/27-12-2026-19-10.tif"),
    ("TEMP", "rete_terra/temp/202612271910_1h_Temp.tif"),
    ("CUM24", "rete_terra/MCM/cum24h/Merging_202612271910_24h.tif"),
])
def test_exact_time_and_expiration(product, key):
    url = "https://s3-prod-dpc-radar.s3.eu-south-1.amazonaws.com/" + key
    assert guard.checked_url(dict(key=key, url=url), product, MS) == url
    with pytest.raises(ValueError):
        guard.checked_url(dict(key=key, url=url), product, MS + 300000)
    with pytest.raises(ValueError, match="expired_download"):
        guard.checked_url(dict(key=key, url=url + "?X-Amz-Date=20261214T000000Z&X-Amz-Expires=300"), product, MS, NOW)


def test_outdated_catalogue_recovers_one_shared_raster(tmp_path, monkeypatch):
    monkeypatch.setenv("METEO_CYCLE_DIR", str(tmp_path))
    monkeypatch.setattr(collector, "now_local", lambda: NOW)
    monkeypatch.setattr(collector, "dpc_last_product", lambda product: {"time": MS - 86400000})
    with MemoryFile() as mem:
        with mem.open(driver="GTiff", height=100, width=100, count=1, dtype="float32",
                      crs="EPSG:4326", transform=from_bounds(14.8, 37.7, 15.8, 38.7, 100, 100)) as ds:
            ds.write(np.zeros((100, 100), dtype="float32"), 1)
        raw = mem.read()
    calls = []
    def fetch(product, ts):
        calls.append((product, ts))
        return raw
    original = collector.dpc_download_product
    monkeypatch.setattr(collector, "dpc_download_product", fetch)
    row = collector.fetch_dpc_product_point("SRI", (5, 15, 30, 1, 3))
    assert calls == [("SRI", MS)]
    assert row["attempts"] == 2 and row["age_minutes"] == 10
    assert original("SRI", MS) == raw
    data = {"dpc_observations": {"products": {"SRI": row}}}
    runtime_quality.update_local_precipitation(data, now=NOW)
    assert data["local_precipitation"]["observation_valid"]
    assert calls == [("SRI", MS)]


def test_failure_redacts_url_and_stops(monkeypatch):
    monkeypatch.setattr(collector, "now_local", lambda: NOW)
    monkeypatch.setattr(collector, "dpc_last_product", lambda p: {"time": MS})
    calls = []
    def fail(product, ts):
        calls.append(product)
        raise RuntimeError("https://example.invalid/?X-Amz-Signature=private")
    monkeypatch.setattr(collector, "dpc_download_product", fail)
    result = collector.fetch_dpc_observations()
    assert len(calls) == 12 and len(result["errors"]) == 6
    assert "private" not in json.dumps(result)
    assert "Nessun nucleo" not in nowcast_engine.summary({"status": "unavailable"})


def test_lightning_newest_valid_only(monkeypatch, tmp_path):
    monkeypatch.setenv("METEO_CYCLE_DIR", str(tmp_path))
    def sample(minute):
        return dict(status="ok", collection=li.COLLECTION_ID,
                    observed_at=f"2026-12-27T19:{minute:02d}:00+00:00",
                    retrieved_at=NOW.isoformat(),
                    radii={str(r): {"flash_count": 0} for r in (5, 10, 20, 30)})
    path = tmp_path / "latest.json"
    path.write_text(json.dumps(sample(15)))
    previous = {"mtg_li": sample(10)}
    assert li.select_snapshot(sample(5), previous, NOW)["selected_from"] == "sync"
    path.write_text("{")
    assert li.select_snapshot(sample(5), previous, NOW)["selected_from"] == "previous"
    assert li.select_snapshot(sample(18), previous, NOW)["selected_from"] == "checkout"
    stale = dict(sample(1), observed_at="2026-12-27T13:00:00+00:00")
    out = li.select_snapshot(li.usable_snapshot(stale, NOW), {"mtg_li": stale}, NOW)
    assert out["status"] == "stale" and "radii" not in out


def test_negative_lightning_alone_inconclusive_and_zero_distance_valid():
    data = {"lightning": {"status": "ok", "age_minutes": 5,
                          "radii": {"20": {"flash_count": 0}}}}
    assert not observation(data)["evaluable"]
    data["lightning"]["radii"]["20"]["flash_count"] = 1
    assert observation(data)["event"]
    data["lightning"]["age_minutes"] = -5
    assert not observation(data)["evaluable"]
    data["nowcast_tracking"] = {"status": "detected", "age_minutes": 5,
                                "candidates": [{"distance_km": 0}, {"distance_km": 26}]}
    assert observation(data)["radar_distance_km"] == 0
    assert observation(data)["event"]


def test_health_bounded_and_idempotent():
    data = {"meta": {}, "dpc_observations": {"products": {"SRI": {"ok": False}}},
            "local_precipitation": {}, "nowcast_tracking": {}}
    for i in range(100):
        data["meta"]["last_check_iso"] = str(i)
        data["source_health"] = guard.source_health(data, data)
    report = guard.source_health(data, data)
    assert report["sample_count"] == 96
    assert report["sources"]["SRI"]["consecutive_failures"] == 96
    assert report == data["source_health"]


def test_hourly_accumulation_alone_does_not_confirm_calm_radar():
    products = {"SRT1": {"ok": True, "stats": [{"radius_km": 5, "max": 0}]}}
    label, level, note = collector.nowcast_from_dpc_and_models(
        {"products": products}, "Moderato", "moderato", "Previsione")
    assert level == "moderato" and "non verificabile" in note
    assert not runtime_quality._has_usable_radar(
        dict(products["SRT1"], timestamp=NOW.isoformat(), age_minutes=1), 35)


@pytest.mark.parametrize("signal", ["VMI", "MTG-LI", "unknown"])
def test_missing_sri_does_not_mask_independent_signals(signal):
    import home_forecast_v2
    data = {"lightning": {"status": "ok", "age_minutes": 5, "radii": {}}}
    if signal == "VMI":
        data["nowcast_tracking"] = {"status": "detected", "product": "VMI",
                                    "age_minutes": 7, "candidates": [{"distance_km": 21}]}
    if signal == "MTG-LI":
        data["lightning"]["radii"]["30"] = {"flash_count": 1}
    simple = home_forecast_v2.simple_nowcast(data)
    data["home_summary"] = {"nowcast_simple": simple}
    runtime_quality.update_local_precipitation(data, now=NOW)
    assert simple["status"] == "watch"
    if signal == "unknown":
        assert simple["indicators"]["lightning"] == "Dato non disponibile"
    else:
        assert "dintorni" in simple["text"]
        assert "non è verificabile" in simple["detail"]


def test_stale_infrared_uses_aligned_utc_recovery(monkeypatch):
    monkeypatch.setattr(collector, "now_local", lambda: NOW)
    monkeypatch.setattr(collector, "dpc_last_product", lambda p: {"time": MS - 86400000})
    expected = int(datetime(2026, 12, 27, 18, 45, tzinfo=timezone.utc).timestamp() * 1000)
    calls = []
    def fetch(product, ts):
        calls.append((product, ts))
        return b"fixture"
    monkeypatch.setattr(collector, "dpc_download_product", fetch)
    monkeypatch.setattr(collector, "sample_geotiff_neighborhoods", lambda *args: [{"count": 1}])
    row = collector.fetch_dpc_product_point("IR_108", (5,))
    assert calls == [("IR_108", expected)]
    assert row["age_minutes"] == 35 and row["recovery_codes"] == ["timestamp_out_of_range"]


def test_transport_errors_are_distinct_and_redacted():
    import requests
    assert guard.error_code(requests.exceptions.SSLError("secret url")) == "tls_error"
    assert guard.error_code(requests.exceptions.ConnectTimeout("secret url")) == "timeout"
    assert guard.error_code(requests.exceptions.ConnectionError("secret url")) == "connection_error"
