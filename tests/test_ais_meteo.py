"""Model-context AIS history: freshness, location integrity, no synthetic backfill."""
from datetime import datetime, timedelta, timezone
import json

import ais_history_update as h

AT = datetime(2026, 12, 6, 18, 30, tzinfo=timezone.utc)


def observation(count=23, status="ok", at=AT):
    return {"schema_version": "1.1", "recent_count": count,
            "status": status, "retrieved_at": at.isoformat()}


def model_data(at=AT, marine_offset_minutes=50, wind_previous=False,
               wind_generated_minutes=1, wind_hour_offset=0):
    hour=at.replace(minute=0,second=0,microsecond=0)+timedelta(hours=wind_hour_offset)
    return {
        "tools_meteogram": {
            "available": True,
            "is_previous_forecast": wind_previous,
            "generated_at": (at-timedelta(minutes=wind_generated_minutes)).isoformat(),
            "hours": [{
                "time": hour.isoformat(), "model_count": 4,
                "wind_kmh": 13.5, "gust_kmh": 25.0, "wind_direction": 340,
            }],
        },
        "tools_marine": {
            "status": "ok",
            "retrieved_at": (at-timedelta(minutes=marine_offset_minutes)).isoformat(),
            "hours": [{
                "time": hour.isoformat(), "wave_height": 0.8,
                "wave_period": 4.5, "wave_direction": 270,
            }],
        },
    }


def test_new_sample_preserves_forecast_context_and_provenance():
    out=h.update({},observation(),now=AT,data=model_data())
    row=out["records"][0]
    assert row["count"] == 23
    assert row["weather"]["wind"]["speed_kmh"] == 13.5
    assert row["weather"]["wind"]["gust_kmh"] == 25
    assert row["weather"]["wind"]["direction_deg"] == 340
    assert row["weather"]["wind"]["models"] == 4
    assert row["weather"]["sea"]["wave_height_m"] == 0.8
    assert row["weather"]["sea"]["wave_period_s"] == 4.5
    assert row["weather"]["sea"]["wave_direction_deg"] == 270
    assert row["weather"]["wind"]["valid_at"] == "2026-12-06T18:00Z"
    assert row["weather"]["wind"]["issued_at"]
    assert row["weather"]["sea"]["issued_at"]
    assert "model" in out["weather_definition"].lower()
    raw=json.dumps(out)
    for forbidden in ('"mmsi"', '"latitude"', '"longitude"', '"name"', '"vessels"', '"track"'):
        assert forbidden not in raw


def test_old_samples_never_backfilled_with_current_model():
    historical_at=AT-timedelta(hours=3)
    previous={"records":[{"at":historical_at.isoformat(),
                          "status":"ok","count":19}]}
    out=h.update(previous,observation(at=AT),now=AT,data=model_data())
    assert len(out["records"])==2
    assert "weather" not in out["records"][0]
    assert "weather" in out["records"][1]


def test_stale_wind_and_marine_are_not_marked_as_valid():
    out=h.update({},observation(),now=AT,data=model_data(marine_offset_minutes=200,
                wind_generated_minutes=65))
    assert "weather" not in out["records"][0]


def test_old_wind_still_allows_valid_marine_only():
    out=h.update({},observation(),now=AT,data=model_data(wind_previous=True))
    assert "wind" not in out["records"][0]["weather"]
    assert "sea" in out["records"][0]["weather"]


def test_marine_stale_status_excluded_even_when_recent():
    data=model_data()
    data["tools_marine"]["status"]="stale"
    out=h.update({},observation(),now=AT,data=data)
    assert "sea" not in out["records"][0]["weather"]
    assert "wind" in out["records"][0]["weather"]


def test_forecast_hour_outside_hour_window_not_matched():
    out=h.update({},observation(),now=AT,data=model_data(wind_hour_offset=3))
    assert "wind" not in out["records"][0]["weather"]
    assert "sea" not in out["records"][0]["weather"]


def test_invalid_or_missing_weather_stays_missing_not_zero():
    data=model_data()
    data["tools_meteogram"]["hours"][0]["wind_kmh"]=None
    data["tools_meteogram"]["hours"][0]["gust_kmh"]=None
    data["tools_marine"]["hours"][0]["wave_height"]=None
    data["tools_marine"]["hours"][0]["wave_period"]=None
    out=h.update({},observation(),now=AT,data=data)
    assert "weather" not in out["records"][0]


def test_failed_ais_has_no_weather_even_if_model_available():
    out=h.update({},observation(status="unavailable",count=None),
                 now=AT,data=model_data())
    assert out["records"][0]["count"] is None
    assert "weather" not in out["records"][0]


def test_retry_keeps_weather_if_second_record_has_none():
    data=model_data()
    first=h.update({},observation(),now=AT,data=data)
    second=h.update(first,observation(at=AT+timedelta(seconds=30)),
                    now=AT+timedelta(seconds=30),data={})
    assert len(second["records"])==1
    assert second["records"][0]["weather"]==first["records"][0]["weather"]


def test_archive_strips_unapproved_fields_from_old_records():
    first=h.update({},observation(),now=AT,data=model_data())
    prev=first.copy()
    prev["records"]=[dict(first["records"][0],mmsi="247123456",
                          weather=dict(first["records"][0]["weather"],
                                       latitude=38.2,ship_name="X"))]
    out=h.update(prev,None,now=AT+timedelta(minutes=1))
    row=out["records"][0]
    assert "mmsi" not in row
    assert "latitude" not in row["weather"]
    assert "ship_name" not in row["weather"]


def test_future_issue_more_than_five_minutes_is_rejected():
    out=h.update({},observation(),now=AT,data=model_data(
        wind_generated_minutes=-10,marine_offset_minutes=-10))
    assert "weather" not in out["records"][0]
