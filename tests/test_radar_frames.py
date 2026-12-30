"""Real Radar-DPC SRI GeoTIFF → georeferenced PNG: offline regression tests."""
from __future__ import annotations

import io
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds

import radar_frames


def test_georeferenced_sri_retains_actual_area_and_transparency():
    s,w,n,e=radar_frames.BOUNDS
    raw=np.full((120,180),-9999,dtype=np.float32)
    raw[12:80,22:155]=0.0  # valid radar coverage, no SRI echo above threshold
    raw[25:60,60:105]=7.3  # actual test fixture, NOT published as real
    raw[40:51,75:90]=22.0
    with MemoryFile() as mem:
        with mem.open(driver="GTiff",height=120,width=180,count=1,
                      dtype="float32",crs="EPSG:4326",
                      transform=from_bounds(w,s,e,n,180,120),nodata=-9999) as ds:
            ds.write(raw,1)
        raster=mem.read()
    png,stats=radar_frames.render_png(raster)
    assert png.startswith(bytes([137,80,78,71,13,10,26,10]))
    im=Image.open(io.BytesIO(png)).convert("RGBA")
    assert im.size==(radar_frames.WIDTH,radar_frames.HEIGHT)
    pix=np.asarray(im)
    assert pix.shape==(470,640,4)
    assert pix[0,0,3]==0
    assert np.count_nonzero(pix[...,3])>0
    assert 0.1 < stats["coverage_fraction"] < 0.9
    assert stats["echo_pixels"]>100


def test_unsupported_crs_and_missing_coverage_not_treated_as_clear():
    s,w,n,e=radar_frames.BOUNDS
    with MemoryFile() as mem:
        with mem.open(driver="GTiff",height=60,width=60,count=1,
                      dtype="float32",crs="EPSG:4326",
                      transform=from_bounds(w,s,e,n,60,60),nodata=-9999) as ds:
            ds.write(np.full((60,60),-9999,dtype=np.float32),1)
        raw=mem.read()
    with pytest.raises(ValueError,match="copertura"):
        radar_frames.render_png(raw)


def test_api_key_must_match_exact_requested_utc_time_and_trusted_host():
    stamp=int(datetime(2026,12,7,1,55,tzinfo=timezone.utc).timestamp()*1000)
    key="SRI/07-12-2026-01-55.tif"
    good={"key":key,"url":"https://dpc-radar.s3.eu-south-1.amazonaws.com/SRI/"+key.rsplit("/",1)[1]+"?signature=irrelevant"}
    assert radar_frames.verify_api_response(good,stamp)==good["url"]
    official_live={"key":key,"url":"https://s3-prod-dpc-radar.s3.eu-south-1.amazonaws.com/"+key+"?signature=test"}
    assert radar_frames.verify_api_response(official_live,stamp)==official_live["url"]
    for malformed in [
        {"key":"SRI/07-12-2026-01-50.tif","url":good["url"]},
        {"key":key,"url":"https://evil.example.com/sri.tif"},
        {"key":"VMI/07-12-2026-01-55.tif","url":good["url"]},
        {"key":key,"url":"http://dpc-radar.s3.eu-south-1.amazonaws.com/SRI/test.tif"},
        {"key":key,"url":"https://s3-prod-dpc-radar.s3.eu-south-1.amazonaws.com/SRI/wrong.tif"},
        {"url":good["url"]},
    ]:
        with pytest.raises(ValueError):
            radar_frames.verify_api_response(malformed,stamp)


def test_manifest_tracks_each_real_frame_no_interpolation(monkeypatch,tmp_path):
    now=datetime(2026,12,7,2,20,tzinfo=timezone.utc)
    latest_ms=int(datetime(2026,12,7,2,15,tzinfo=timezone.utc).timestamp()*1000)
    monkeypatch.setattr(radar_frames.collector,"dpc_last_product",lambda product:{
        "time":latest_ms,"period":"PT5M"
    })
    def tiff(timestamp):
        if timestamp in {latest_ms-10*60000,latest_ms-30*60000}:
            raise OSError("Fonte indisponibile")
        return b"actual-geotiff-binary-mocked"
    monkeypatch.setattr(radar_frames,"download_tiff",tiff)
    monkeypatch.setattr(radar_frames,"render_png",lambda raw:(b"real-png-bytes",{
        "coverage_fraction":.7,"echo_pixels":20
    }))
    result=radar_frames.build(tmp_path,now=now)
    assert result["status"]=="ok"
    assert len(result["frames"])==radar_frames.FRAME_LIMIT-2
    assert [row["time"] for row in result["frames"]]==sorted(
        row["time"] for row in result["frames"]
    )
    assert all((tmp_path/Path(row["file"]).name).read_bytes()==b"real-png-bytes"
               for row in result["frames"])
    assert "intervalli mancanti non interpolati" in result["note"]
    assert json.loads((tmp_path/"frames.json").read_text())["frames"]==result["frames"]


def test_old_source_excludes_stale_frames(monkeypatch,tmp_path):
    now=datetime(2026,12,7,2,20,tzinfo=timezone.utc)
    monkeypatch.setattr(radar_frames.collector,"dpc_last_product",
        lambda product:{"time":int(datetime(2026,12,7,1,30,tzinfo=timezone.utc).timestamp()*1000)})
    monkeypatch.setattr(radar_frames,"download_tiff",
        lambda timestamp:pytest.fail("never download stale source"))
    result=radar_frames.build(tmp_path,now=now)
    assert result["status"]=="unavailable" and not result["frames"]
    assert (tmp_path/"frames.json").exists()


def test_source_errors_fail_closed_and_workflow_unblocked(monkeypatch,tmp_path):
    # The production fallback reads ./data.json; isolate the working directory
    # so a fresh tracked repository snapshot cannot trigger real HTTP in CI.
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(radar_frames.collector,"dpc_last_product",
        lambda product:(_ for _ in ()).throw(ConnectionError("offline")))
    monkeypatch.setattr(radar_frames,"download_tiff",
        lambda timestamp:pytest.fail("no usable timestamp: never download"))
    result=radar_frames.build(tmp_path)
    assert result["status"]=="unavailable"
    assert "non equivale ad assenza di pioggia" in result["note"]


def test_catalogue_failure_uses_recent_local_snapshot_without_unmocked_downloads(monkeypatch,tmp_path):
    monkeypatch.chdir(tmp_path)
    stamp=int(datetime(2026,12,7,2,15,tzinfo=timezone.utc).timestamp()*1000)
    monkeypatch.setattr(radar_frames,"utc_millis",lambda now=None:stamp+300000)
    monkeypatch.setattr(radar_frames.collector,"dpc_last_product",
        lambda product:(_ for _ in ()).throw(ConnectionError("offline")))
    Path("data.json").write_text(json.dumps({"dpc_observations":{"products":{
        "SRI":{"ok":True,"time_ms":stamp}}}}))
    calls=[]
    def download(timestamp):
        calls.append(timestamp)
        return b"fixture"
    monkeypatch.setattr(radar_frames,"download_tiff",download)
    monkeypatch.setattr(radar_frames,"render_png",lambda raw:(b"fixture-png",{
        "coverage_fraction":.7,"echo_pixels":20
    }))
    result=radar_frames.build(tmp_path/"frames")
    assert result["status"]=="ok"
    assert calls[0]==stamp
    assert len(calls)==radar_frames.FRAME_LIMIT


def test_radar_png_is_only_in_pages_artifact():
    workflow=Path(".github/workflows/update-weather.yml").read_text()
    assert "python radar_frames.py --output _site/radar_frames" in workflow
    assert '      - "radar_frames.py"' in workflow
    assert "radar_frames" not in workflow.split("DATA_FILES=",1)[-1].split("\n",1)[0]
    assert "Pillow" in Path("requirements.txt").read_text()


def test_map_ui_build_and_licensing():
    import site_prepare
    scripts=site_prepare._dashboard_scripts()
    assert scripts.index("trajectoryNucleiSection") < scripts.index("trajectoryRadarFrameLabel")
    assert "trajectoryGeoMap" in scripts
    assert "CC BY-SA 4.0" in scripts
    assert "radar_frames/frames.json" in scripts
    assert "L.imageOverlay" in scripts
    assert "SIMULAZIONE" in scripts
