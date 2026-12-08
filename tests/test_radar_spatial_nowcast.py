"""Offline regression for experimental spatial projection built from REAL-frame format.

Artificial raster fixtures here are ONLY unit tests, never published on the site.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import io

import numpy as np
from PIL import Image

import radar_spatial_nowcast as model


def sample(shift_y, shift_x, size=(470, 640)):
    img=np.zeros((*size,4),dtype=np.uint8)
    img[155+shift_y:193+shift_y,200+shift_x:246+shift_x,:]=[78,195,86,190]
    img[163+shift_y:178+shift_y,217+shift_x:231+shift_x,:]=[250,172,37,211]
    return img


def save(root, time, arr):
    name=f"sri-{int(time.timestamp()*1000)}.png"
    buffer=io.BytesIO()
    Image.fromarray(arr,mode="RGBA").save(buffer,format="PNG")
    (root/name).write_bytes(buffer.getvalue())
    return {"time":time.isoformat().replace("+00:00","Z"),"file":"radar_frames/"+name}


def test_spatial_advection_creates_projection_from_three_coherent_observations(tmp_path):
    base=datetime(2026,12,8,1,0,tzinfo=timezone.utc)
    rows=[save(tmp_path,base+timedelta(minutes=i*10),sample(i*2,i*3))
          for i in range(3)]
    result=model.forecast_layers(rows,tmp_path,[37.72,14.67,38.69,15.99],
       (base+timedelta(minutes=21)).isoformat())
    assert result["status"]=="experimental",result
    assert {row["horizon_minutes"] for row in result["forecast"]}=={15,30,60}
    assert result["hindcast_iou"]>=.3
    assert result["method"]=="global_phase_correlation_advection_v1"
    for row in result["forecast"]:
        assert row["kind"]=="experimental_projection"
        assert row["based_on"]==rows[-1]["time"]
        arr=model.rgba((tmp_path/Path(row["file"]).name).read_bytes())
        assert np.count_nonzero(arr[...,3])>0
        assert np.array_equal(arr[arr[...,3]>0,:3][0],np.array([36,157,235]))


def test_spatial_advection_rejects_missing_frame_and_bad_timing(tmp_path):
    base=datetime(2026,12,8,1,0,tzinfo=timezone.utc)
    rows=[save(tmp_path,base+timedelta(minutes=m),sample(i*2,i*3))
          for i,m in enumerate((0,10,35))]
    result=model.forecast_layers(rows,tmp_path,[37.72,14.67,38.69,15.99],
       (base+timedelta(minutes=36)).isoformat())
    assert result["status"]=="unavailable" and not result["forecast"]
    assert not list(tmp_path.glob("projection-*.png"))


def test_spatial_advection_rejects_no_echo_and_unphysical_jump(tmp_path):
    base=datetime(2026,12,8,1,0,tzinfo=timezone.utc)
    rows=[save(tmp_path,base+timedelta(minutes=10*i),
               sample(i*80,i*100) if i<2 else np.zeros((470,640,4),dtype=np.uint8))
          for i in range(3)]
    result=model.forecast_layers(rows,tmp_path,[37.72,14.67,38.69,15.99],
       (base+timedelta(minutes=21)).isoformat())
    assert result["status"]=="unavailable"
    assert result["forecast"]==[]


def test_translation_has_no_wraparound():
    arr=np.zeros((20,20),dtype=np.uint8)
    arr[3:5,3:5]=1
    shifted=model.shift_no_wrap(arr,-9,-9)
    assert not shifted.any()


def test_projection_is_separate_from_official_radar_data():
    from pathlib import Path
    script=Path("trajectory_map_ui.js").read_text(encoding="utf-8")
    assert "PROIEZIONE SPERIMENTALE" in script
    assert "projectionRows()" in script
    assert "projection-(15|30|60)" in script
    assert "forecastHorizon=0" in script
    html=Path("trajectory_nuclei_ui.js").read_text(encoding="utf-8")
    for minute in ("15","30","60"):
        assert f'data-spatial-horizon="{minute}"' in html


def test_dense_optical_flow_recovers_two_opposing_rain_systems(tmp_path):
    import radar_multivector_nowcast as multivector
    base=datetime(2026,12,8,1,0,tzinfo=timezone.utc)

    def two_systems(index):
        img=np.zeros((470,640,4),dtype=np.uint8)
        img[110+index*3:155+index*3,160+index*5:210+index*5]=[78,195,86,190]
        img[280-index*3:325-index*3,400-index*6:452-index*6]=[78,195,86,190]
        return img

    rows=[save(tmp_path,base+timedelta(minutes=10*i),two_systems(i))
          for i in range(3)]
    result=multivector.derive(
        rows,tmp_path,[37.72,14.67,38.69,15.99],
        (base+timedelta(minutes=21)).isoformat()
    )
    assert result["status"]=="experimental",result
    assert result["method"]=="farneback_component_advection_v1"
    assert result["hindcast_iou"]>=.35
    assert len(result["vectors"])==2
    headings=[float(v["bearing_deg"]) for v in result["vectors"]]
    difference=abs((headings[0]-headings[1]+180)%360-180)
    assert difference>120
    assert {row["horizon_minutes"] for row in result["forecast"]}=={15,30,60}
    for projection in result["forecast"]:
        assert (tmp_path/Path(projection["file"]).name).exists()


def test_multivector_rejects_a_single_precipitation_system(tmp_path):
    import radar_multivector_nowcast as multivector
    base=datetime(2026,12,8,1,0,tzinfo=timezone.utc)
    rows=[save(tmp_path,base+timedelta(minutes=i*10),sample(i*2,i*3))
          for i in range(3)]
    result=multivector.derive(
        rows,tmp_path,[37.72,14.67,38.69,15.99],
        (base+timedelta(minutes=21)).isoformat()
    )
    assert result["status"]=="unavailable"
    assert result["vectors"]==[] and result["forecast"]==[]


def test_multivector_rejects_missing_intermediate_scan(tmp_path):
    import radar_multivector_nowcast as multivector
    base=datetime(2026,12,8,1,0,tzinfo=timezone.utc)
    rows=[save(tmp_path,base+timedelta(minutes=i*15),sample(i*2,i*3))
          for i in range(3)]
    result=multivector.derive(
        rows,tmp_path,[37.72,14.67,38.69,15.99],
        (base+timedelta(minutes=31)).isoformat()
    )
    assert result["status"]=="unavailable"
    assert not list(tmp_path.glob("projection-*.png"))
