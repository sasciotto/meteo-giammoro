from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from nowcast_v5 import evolve, scene
from radar_frames import BOUNDS, CENTER_LAT, CENTER_LON, HEIGHT, WIDTH

NOW = datetime(2026,12,27,19,30,tzinfo=timezone.utc)


def cell(x, intensity=4, y=0):
    return dict(x=x,y=y,intensity=intensity,area=5)


def run(*scans):
    rows = [((NOW-timedelta(minutes=10*(len(scans)-1-i))).isoformat(), scan)
            for i,scan in enumerate(scans)]
    return evolve(rows, NOW)


def test_motion_against_known_path():
    out = run([cell(-22,3)], [cell(-18,5)], [cell(-14,7)])
    c = out["cells"][0]
    assert c["direction"]=="E" and c["speed_kmh"]==24
    assert c["phase"]=="in intensificazione"
    assert c["approach"]=="in avvicinamento"
    assert [p["distance_km"] for p in c["projections"]]==[8,2,10]
    assert c["hindcast_error_km"]==0 and out["mode"]=="shadow"


def test_birth_decay_and_loss():
    assert run([], [cell(8)], [cell(9)])["cells"][0]["phase"]=="possibile formazione"
    assert run([cell(10,9)], [cell(11,6)], [cell(12,4)])["cells"][0]["phase"]=="in attenuazione"
    assert len(run([cell(10,9)], [cell(11,6)], [])["lost"])==1
    assert not run([cell(10,9)], [cell(11,6)], None)["lost"]
    assert not run([cell(10,9)], [cell(11,6)], [cell(33)])["cells"]


@pytest.mark.parametrize("a,b,c", [
    ([cell(4)],None,[cell(8)]), ([cell(1)],[cell(5)],[cell(1)]),
    ([cell(-3),cell(3)],[cell(-2),cell(2)],[cell(0)]),
    ([cell(-20)],[cell(0)],[cell(20)]), ([cell(1)],[cell(1)],[cell(1)])])
def test_no_speculative_motion(a,b,c):
    assert not run(a,b,c)["cells"][0]["projections"]


def test_time_integrity():
    for delay in (-1,36):
        assert evolve([((NOW-timedelta(minutes=delay)).isoformat(),[])],NOW)["status"]=="unavailable"
    for gap in (0,20):
        rows=[((NOW-timedelta(minutes=gap)).isoformat(),[cell(1)]),(NOW.isoformat(),[cell(2)])]
        assert len(evolve(rows,NOW)["times"])==1


def test_real_grid_geometry_and_missing_pixels():
    values=np.zeros((HEIGHT,WIDTH),dtype=np.float32)
    valid=np.ones_like(values,dtype=bool)
    args=(values,valid,BOUNDS,(CENTER_LAT,CENTER_LON))
    assert scene(*args)==[]
    values[230:240,310:320]=6
    values[200,200]=30
    found=scene(*args)
    assert len(found)==1 and found[0]["intensity"]==6
    valid[232,314]=False
    assert scene(*args) is None
