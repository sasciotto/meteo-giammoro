"""MTG Level-2 calibrated cloud-top temperature: numeric, geolocation and latency gates."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np
from netCDF4 import Dataset
import pytest
import mtg_ctth as ctth


def make_file(path, temperature=245.0, units="K", location=True):
    with Dataset(str(path),"w") as ds:
        ds.createDimension("y",20)
        ds.createDimension("x",20)
        t=ds.createVariable("cloud_top_temperature","f4",("y","x"))
        t.units=units
        t[:]=np.full((20,20),temperature,dtype=np.float32)
        if location:
            lat=ds.createVariable("latitude","f4",("y","x"))
            lon=ds.createVariable("longitude","f4",("y","x"))
            lat.units="degrees_north"
            lon.units="degrees_east"
            lat[:]=np.tile(np.linspace(38.1,38.3,20)[:,None],(1,20))
            lon[:]=np.tile(np.linspace(15.1,15.5,20)[None,:],(20,1))


def test_calibrated_cloud_temperature_cooling_is_descriptive_only(tmp_path):
    a=tmp_path/"a.nc";b=tmp_path/"b.nc"
    make_file(a,temperature=245);make_file(b,temperature=241)
    now=datetime(2026,12,8,15,0,tzinfo=timezone.utc)
    result=ctth.build(tmp_path/"ctth.json",now=now,pair=(
        a,b,now-timedelta(minutes=20),now-timedelta(minutes=10)))
    assert result["status"]=="descriptive"
    assert result["temperature_c"]==-32.1
    assert result["cooling_k_per_10min"]==-4.0
    assert result["diagnostic"]["cooling_pixel_fraction_3k"]==1.0
    assert result["diagnostic"]["motion_compensated"] is False
    assert result["convection_detected"] is False


def test_reject_untagged_temperature_or_unknown_geolocation(tmp_path):
    a=tmp_path/"bad.nc";make_file(a,temperature=240,units="C")
    with pytest.raises(ValueError,match="Kelvin"):
        ctth.read_geolocated_ctth(a)
    b=tmp_path/"no_geo.nc";make_file(b,location=False)
    with pytest.raises(ValueError,match="missing or ambiguous"):
        ctth.read_geolocated_ctth(b)


def test_ctth_reject_stale_or_nonconsecutive_or_unmatched_scans(tmp_path):
    a=tmp_path/"a.nc";b=tmp_path/"b.nc"
    make_file(a);make_file(b)
    arr0=ctth.read_geolocated_ctth(a)
    arr1=ctth.read_geolocated_ctth(b)
    now=datetime(2026,12,8,15,0,tzinfo=timezone.utc)
    with pytest.raises(ValueError,match="not consecutive"):
        ctth.compare(arr0,arr1,now-timedelta(minutes=40),now-timedelta(minutes=10),now=now)
    with pytest.raises(ValueError,match="stale"):
        ctth.compare(arr0,arr1,now-timedelta(minutes=80),now-timedelta(minutes=70),now=now)
    changed=list(arr1)
    changed[1]=changed[1]+0.1
    with pytest.raises(ValueError,match="geolocation changed"):
        ctth.compare(arr0,tuple(changed),now-timedelta(minutes=20),now-timedelta(minutes=10),now=now)


def test_ctth_unavailable_without_credentials_and_never_uses_ir_png(monkeypatch,tmp_path):
    monkeypatch.delenv("EUMETSAT_CONSUMER_KEY",raising=False)
    monkeypatch.delenv("EUMETSAT_CONSUMER_SECRET",raising=False)
    result=ctth.build(tmp_path/"ctth.json")
    assert result["status"]=="not_configured"
    assert result["temperature_c"] is None
    assert result["cooling_k_per_10min"] is None
    assert result["convection_detected"] is False


def test_ctth_isolated_from_alerts_and_published_as_readiness():
    workflow=Path(".github/workflows/update-weather.yml").read_text()
    assert "python mtg_ctth.py --output _site/satellite_frames/ctth.json" in workflow
    js=Path("trajectory_map_ui.js").read_text()
    assert "satellite_frames/ctth.json" in js
    assert "calibrated_l2_geolocated" in js
    assert "Nessun allarme derivato" in js


def test_catalogue_freshness_uses_only_valid_dated_metadata():
    from types import SimpleNamespace
    now = datetime(2026, 12, 18, 14, 30, tzinfo=timezone.utc)

    class Collection:
        def search(self, *, dtstart, dtend):
            assert dtstart == now - timedelta(minutes=90)
            assert dtend == now
            return [SimpleNamespace(sensing_end=now - timedelta(minutes=10)),
                    SimpleNamespace(sensing_end=now - timedelta(minutes=10)),
                    SimpleNamespace(sensing_end=now - timedelta(minutes=20)),
                    SimpleNamespace(sensing_end=now - timedelta(minutes=60)),
                    SimpleNamespace(sensing_end=now + timedelta(minutes=5)),
                    SimpleNamespace(sensing_end=None)]

    report = ctth.catalogue_freshness(Collection(), now)
    assert report["status"] == "recent_metadata"
    assert report["latest_sensing_end"] == "2026-12-18T14:20:00Z"
    assert report["age_minutes"] == 10
    assert report["fresh_distinct_times"] == 2

    class Empty:
        def search(self, **kwargs):
            return []

    report = ctth.catalogue_freshness(Empty(), now)
    assert report["status"] == "no_recent_dated_metadata"
    assert report["age_minutes"] is None
    assert report["latest_sensing_end"] is None
    assert report["fresh_distinct_times"] == 0
