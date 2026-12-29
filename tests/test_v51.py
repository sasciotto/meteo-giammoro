from datetime import datetime, timezone, timedelta
import numpy as np
import pytest
import radar_frames as rf
from nowcast_v5 import evolve,scene
from v51_history import update,summarize

now=datetime(2026,12,29,tzinfo=timezone.utc)

def cell(x):
    return {"x":x,"y":0,"area":4,"intensity":5}


@pytest.mark.parametrize("a,b",[(5,10),(10,15),(15,5)])
def test_variable_scans(a,b):
    rows=[((now-timedelta(minutes=m)).isoformat(),[cell(8+m*.4)]) for m in (a+b,b,0)]
    c=evolve(rows,now)["cells"][0]
    assert c["speed_kmh"]==24 and c["direction"]=="O"
    assert c["projections"][0]["distance_km"]==2
    assert c["projections"][0]["spread_km"]<c["projections"][-1]["spread_km"]


def test_partial():
    v=np.zeros((rf.HEIGHT,rf.WIDTH),dtype=np.float32)
    good=np.ones_like(v,dtype=bool)
    good[235,200]=False
    v[230:245,395:410]=5
    scan=scene(v,good,rf.BOUNDS,(rf.CENTER_LAT,rf.CENTER_LON))
    assert scan.missing==("O",)
    result=evolve([(now.isoformat(),scan)],now)
    assert result["cells"][0]["sector"]=="E" and result["excluded_sectors"]==["O"]


def test_reserve():
    payload={"host":"https://tilecache.rainviewer.com","radar":{"past":[{"time":100,"path":"/v2/radar/100"}]}}
    assert rf.reserve_time(payload,105)==100
    assert rf.reserve_time(payload,99) is None
    assert rf.reserve_time(payload,2300) is None
    payload["host"]="https://example.com"
    assert rf.reserve_time(payload,105) is None


def test_archive():
    r=evolve([((now-timedelta(minutes=m)).isoformat(),[cell(8+m*.4)]) for m in (20,10,0)],now)
    rows=update([],r,now+timedelta(minutes=9))
    assert update(rows,r,now)==rows and len(rows)==1
    assert summarize(rows)["by_minutes"][15]["precision"] is None
    future=now+timedelta(minutes=15)
    obs=evolve([(future.isoformat(),[cell(2)])],future)
    rows=update(rows,obs,future)
    assert summarize(rows)["by_minutes"][15]["hits"]==1
    assert update([],r,future)[0]["predictions"] == [{"minutes":30}]


def test_opaque_frame_identifier():
    row={"time":100,"path":"/v2/radar/abceaa7de41c"}
    data={"host":"https://tilecache.rainviewer.com","radar":{"past":[row]}}
    assert rf.reserve_time(data,150)==100
    row["path"]="/v2/radar/../other"
    assert rf.reserve_time(data,150) is None
