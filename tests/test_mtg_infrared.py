"""MTG IR10.5 WMS observation tests. Fake imagery never published as weather."""
from __future__ import annotations
import io
from datetime import datetime, timezone, timedelta
from pathlib import Path
import numpy as np
from PIL import Image
import mtg_infrared as mtg


def capabilities(time_dimension, layer="mtg_fd:ir105_hrfi"):
    return ('<?xml version="1.0"?><WMT_MS_Capabilities><Capability><Layer>'
            '<Layer><Name>'+layer+'</Name><Dimension name="time" units="ISO8601"></Dimension>'
            '<Extent name="time">'+time_dimension+'</Extent></Layer>'
            '</Layer></Capability></WMT_MS_Capabilities>').encode()


def test_wms_layer_timestamp_requires_exact_ir10_5_layer_and_recent_times():
    now=datetime(2026,12,8,14,30,tzinfo=timezone.utc)
    payload=capabilities("2026-12-08T13:40:00Z/2026-12-08T14:20:00Z/PT10M")
    times=mtg.available_times(payload,now)
    assert [mtg.iso(t) for t in times][-2:]==[
        "2026-12-08T14:10:00Z","2026-12-08T14:20:00Z"]
    try:
        mtg.available_times(capabilities("2026-12-08T14:20:00Z","another:layer"),now)
        assert False, "Unknown WMS layer accepted"
    except ValueError:
        pass


def test_wms_stale_time_does_not_create_ir_observations():
    now=datetime(2026,12,8,14,30,tzinfo=timezone.utc)
    assert mtg.available_times(capabilities(
        "2026-12-08T12:00:00Z/2026-12-08T12:20:00Z/PT10M"),now)==[]


def test_cloud_ir_manifest_uses_real_timestamps_without_kelvin(monkeypatch,tmp_path):
    now=datetime(2026,12,8,14,30,tzinfo=timezone.utc)
    xml=capabilities("2026-12-08T14:00:00Z/2026-12-08T14:20:00Z/PT10M")
    image=np.zeros((mtg.SIZE[1],mtg.SIZE[0],4),dtype="uint8")
    image[90:140,120:190]=[125,140,165,255]
    buf=io.BytesIO()
    Image.fromarray(image,mode="RGBA").save(buf,format="PNG")
    png=buf.getvalue()
    calls=[]
    def mock_fetch(session,params,limit,timeout=(5,12)):
        calls.append(params)
        if params["REQUEST"]=="GetCapabilities":return xml
        assert params["LAYERS"]==mtg.LAYER
        assert params["TIME"] in ("2026-12-08T14:10:00Z","2026-12-08T14:20:00Z")
        return png
    monkeypatch.setattr(mtg,"_fetch_limited",mock_fetch)
    manifest=mtg.build(tmp_path,now=now,session=object())
    assert manifest["status"]=="observed",manifest
    assert len(manifest["frames"])==2
    assert manifest["temperature_c"] is None
    assert manifest["cooling_rate_c_per_10min"] is None
    assert manifest["temperature_verified"] is False
    assert manifest["convection_detected"] is False
    assert all((tmp_path/Path(r["file"]).name).read_bytes()==png for r in manifest["frames"])
    assert calls[-1]["TIME"]=="2026-12-08T14:20:00Z"


def test_invalid_or_empty_ir_image_fails_closed(monkeypatch,tmp_path):
    now=datetime(2026,12,8,14,30,tzinfo=timezone.utc)
    xml=capabilities("2026-12-08T14:00:00Z/2026-12-08T14:20:00Z/PT10M")
    monkeypatch.setattr(mtg,"_fetch_limited",
        lambda session,params,limit,timeout=(5,12):
        xml if params["REQUEST"]=="GetCapabilities" else b"<ServiceException>no coverage</ServiceException>")
    manifest=mtg.build(tmp_path,now=now,session=object())
    assert manifest["status"]=="unavailable" and not manifest["frames"]
    assert manifest["temperature_c"] is None


def test_ir_isolated_from_alerts_and_website_uses_timestamped_frames():
    workflow=Path(".github/workflows/update-weather.yml").read_text()
    assert "python mtg_infrared.py --output _site/satellite_frames" in workflow
    js=Path("trajectory_map_ui.js").read_text()
    assert "satellite_frames/frames.json" in js
    assert "observed_wms_visualization" in js
    assert "temperature" in Path("mtg_infrared.py").read_text()
    assert "Nessuna intensificazione convettiva confermata" in js
