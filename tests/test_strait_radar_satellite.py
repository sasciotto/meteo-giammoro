"""Strait diagnostic: strict clock alignment, observed rain and coverage truth."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import numpy as np
import strait_radar_satellite as compare
import radar_frames


NOW=datetime(2026,12,8,15,0,tzinfo=timezone.utc)

def row(minutes_ago=5,rain=True,coverage=True):
    return {"time":(NOW-timedelta(minutes=minutes_ago)).isoformat(),
            "area_30km":{"coverage":"verified" if coverage else "unverified",
                      "valid_fraction":0.95 if coverage else 0.02,
                      "rain_detected":rain if coverage else None,
                      "echo_pixels":20 if rain and coverage else 0 if coverage else None,
                      "max_sri_mm_h":4.2 if rain else 0.0}}

def ir(minutes_ago=7):
    return {"status":"observed","layer":"mtg_fd:ir105_hrfi",
            "frames":[{"time":(NOW-timedelta(minutes=minutes_ago)).isoformat(),
                       "kind":"observed_wms_visualization",
                       "file":"satellite_frames/ir105-0000000000000.png"}]}


def test_strictly_aligned_rain_radar_and_ir_does_not_infer_impact():
    outcome=compare.create({"frames":[row(5,True)]},ir(7),NOW)
    assert outcome["status"]=="synchronized"
    assert outcome["radar"]["status"]=="radar_echo"
    assert outcome["radar"]["max_sri_mm_h"]==4.2
    assert outcome["satellite"]["status"]=="image_available"
    assert outcome["synchronization"]["difference_minutes"]==2
    assert outcome["impact_on_giammoro"]=="not_assessed"
    assert outcome["external_meteoradar"]["status"]=="not_verified"


def test_broad_clouds_without_radar_echo_does_not_become_a_nucleus():
    outcome=compare.create({"frames":[row(5,False)]},ir(6),NOW)
    assert outcome["status"]=="synchronized"
    assert outcome["radar"]["status"]=="no_radar_echo"
    assert outcome["trajectory"]=="not_inferred"


def test_satellite_radar_time_mismatch_is_not_simultaneous():
    outcome=compare.create({"frames":[row(5,True)]},ir(29),NOW)
    assert outcome["status"]=="partial"
    assert outcome["synchronization"]["aligned"] is False
    assert outcome["synchronization"]["difference_minutes"]==24


def test_missing_radar_coverage_is_unknown_not_zero_rain():
    outcome=compare.create({"frames":[row(5,False,False)]},ir(7),NOW)
    assert outcome["radar"]["status"]=="coverage_unverified"
    assert outcome["status"]=="partial"
    outcome=compare.create({"frames":[]},ir(7),NOW)
    assert outcome["radar"]["status"]=="unavailable"


def test_stale_data_is_not_claimed_current():
    outcome=compare.create({"frames":[row(60,True)]},ir(60),NOW)
    assert outcome["status"]=="partial"
    assert outcome["radar"]["time"] is None
    assert outcome["satellite"]["time"] is None


def test_legacy_strait_stats_of_original_raster_require_geographic_coverage():
    arr=np.zeros((radar_frames.HEIGHT,radar_frames.WIDTH),dtype=np.float32)
    valid=np.ones_like(arr,dtype=bool)
    # Calculate near center of the Strait bounds, which must be inside crop.
    lat,lon=38.2,15.58
    s,w,n,e=radar_frames.BOUNDS
    y=int((n-lat)/(n-s)*radar_frames.HEIGHT)
    x=int((lon-w)/(e-w)*radar_frames.WIDTH)
    arr[y:y+4,x:x+4]=3.5
    info=radar_frames.strait_stats(arr,valid)
    assert info["coverage"]=="verified"
    assert info["rain_detected"] is True
    assert info["max_sri_mm_h"]==3.5
    assert info["echo_pixels"]==16
    valid[:]=False
    assert radar_frames.strait_stats(arr,valid)["rain_detected"] is None


def test_giammoro_radius_30km_includes_all_directions_not_outside():
    arr=np.zeros((radar_frames.HEIGHT,radar_frames.WIDTH),dtype=np.float32)
    valid=np.ones_like(arr,dtype=bool)
    south,west,north,east=radar_frames.BOUNDS
    def mark(lat,lon):
        y=int((north-lat)/(north-south)*radar_frames.HEIGHT)
        x=int((lon-west)/(east-west)*radar_frames.WIDTH)
        arr[y:y+3,x:x+3]=3.0
    # North, south, east and west, all within 30 km.
    for lat,lon in [(38.43,15.31816),(37.98,15.31816),(38.2018,15.57),(38.2018,15.08)]:
        mark(lat,lon)
    result=radar_frames.area_30km_stats(arr,valid)
    assert result["coverage"]=="verified"
    assert result["rain_detected"] is True
    assert result["echo_pixels"]==36
    # A distant echo 40+ km to the east must not affect the area.
    arr[:]=0.0
    mark(38.2018,15.82)
    result=radar_frames.area_30km_stats(arr,valid)
    assert result["rain_detected"] is False
    assert result["echo_pixels"]==0
    # Insufficient spatial coverage is unknown, never classified as no rain.
    valid[:]=False
    assert radar_frames.area_30km_stats(arr,valid)["rain_detected"] is None


def test_workflow_and_ui_include_diagnostic():
    workflow=Path(".github/workflows/update-weather.yml").read_text()
    assert "python strait_radar_satellite.py" in workflow
    js=Path("trajectory_map_ui.js").read_text()
    assert "comparison/strait.json" in js
    assert "MeteoRadar: screenshot esterno non verificato" in js
    assert "trajectoryStraitComparisonStatus" in Path("trajectory_nuclei_ui.js").read_text()
    assert "30 km da Giammoro" in js
    assert "radius_km" in js
    assert "area_30km" in Path("radar_frames.py").read_text()
