"""Only real dated radar centroid observations enter the public replay archive."""
from datetime import datetime, timedelta, timezone

from trajectory_observations import build, observation

NOW=datetime(2026,12,7,16,0,tzinfo=timezone.utc)

def payload(timestamp, status="detected", lat=38.2, lon=15.1, track="track-1"):
    return {"nowcast_tracking":{
        "status":status,"product":"SRI","timestamp":timestamp,
        "track_id":track,"cell":{"lat":lat,"lon":lon,"peak_value":6.2},
        "association":{"status":"matched"},"track_quality":{"status":"good"},
    }}

def test_only_genuine_dated_detected_radar_cells_are_archived():
    valid=payload("2026-12-07T15:50:00+00:00")
    out=observation(valid,"a"*40,NOW)
    assert out["source_commit"]=="a"*40
    assert out["lat"]==38.2
    assert out["product"]=="SRI"
    assert observation(payload("2026-12-07T15:50:00+00:00",status="no_cell"),"",NOW) is None
    assert observation(payload("2026-12-07T15:50:00+00:00",lat=0), "",NOW) is None
    assert observation(payload("2026-11-15T15:50:00+00:00"),"",NOW) is None
    assert observation(payload("2026-12-07T15:50:00"),"",NOW) is None


def test_repeated_git_snapshots_deduplicate_same_observed_time_and_position():
    first=payload("2026-12-07T15:50:00+00:00")
    historic={"nowcast_tracking":dict(first["nowcast_tracking"])}
    result=build(first,{},now=NOW,commits=["a"*40,"b"*40],
                 loader=lambda sha:historic)
    assert result["status"]=="available"
    assert len(result["observations"])==1
    assert result["observations"][0]["source_commit"]=="a"*40
    assert result["backfill_completed"] is True


def test_real_archive_retains_distinct_observations_and_prunes_expired_rows():
    good=observation(payload("2026-12-07T15:50:00+00:00"),"",NOW)
    stale=dict(good,timestamp="2026-11-01T10:00:00+00:00")
    extra=dict(good,timestamp="2026-12-07T15:40:00+00:00",lon=15.2)
    result=build(payload("2026-12-07T15:50:00+00:00"),
                 {"observations":[good,stale,extra],"backfill_completed":True},
                 now=NOW,commits=[])
    assert result["status"]=="available"
    assert len(result["observations"])==2
    assert [r["timestamp"] for r in result["observations"]]==sorted(
        r["timestamp"] for r in result["observations"])
