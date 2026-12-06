"""Regression tests for the non-blocking AIS stability monitor."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import ais_stability_monitor as monitor

NOW = datetime(2026, 12, 6, 18, 30, tzinfo=timezone.utc)


def source(at=NOW, status="ok", count=24):
    return {"tools_ais": {"status": status, "recent_count": count,
                          "retrieved_at": at.isoformat(),
                          "vessels": [{"mmsi": "247123456", "latitude": 38.25}]}}


def record(ago_min, status="ok", count=24):
    return {"at": (NOW-timedelta(minutes=ago_min)).isoformat(),
            "status": status, "count": count}


def archive(records):
    return {"schema_version": "1.0", "records": records}


def test_current_collector_and_history_are_healthy():
    out = monitor.summarize(source(), archive([record(29), record(14)]), now=NOW)
    assert out["status"] == "healthy"
    assert out["diagnostic_recent"] is True
    assert out["archive_recent"] is True
    assert out["logged_attempts_24h"] == 2
    assert out["valid_samples_24h"] == 2
    assert out["observed_gaps_over_35_min_24h"] == 0
    assert "mmsi" not in json.dumps(out)
    assert "latitude" not in json.dumps(out)


def test_gap_is_detected_but_not_synthesized_as_zero_or_transit():
    rows = [record(140),record(92),record(90),record(30),record(15)]
    out = monitor.summarize(source(), archive(rows), now=NOW)
    assert out["status"] == "healthy"
    assert out["logged_attempts_24h"] == 5
    assert out["observed_gaps_over_35_min_24h"] == 2
    assert out["longest_observed_gap_min_24h"] == 60
    assert "transiti" in out["interpretation"]


def test_source_unavailable_is_reported_without_claiming_no_vessels():
    out = monitor.summarize(source(status="unavailable", count=None),
                            archive([record(10, "unavailable", None)]), now=NOW)
    assert out["status"] == "attention"
    assert out["source_unavailable_24h"] == 1
    assert out["valid_samples_24h"] == 0
    assert out["diagnostic_status"] == "unavailable"


def test_uncertain_coverage_is_not_a_zero_count():
    out = monitor.summarize(source(status="no_recent_positions", count=0),
                            archive([record(2, "no_recent_positions", None)]), now=NOW)
    assert out["status"] == "attention"
    assert out["coverage_unverified_24h"] == 1


def test_stale_and_future_diagnostic_do_not_appear_healthy():
    for at in (NOW-timedelta(minutes=36), NOW+timedelta(minutes=6)):
        out=monitor.summarize(source(at=at),archive([record(1)]),now=NOW)
        assert out["status"]=="attention"
        assert out["diagnostic_recent"] is False


def test_recent_ais_with_missing_or_old_archive_is_attention():
    for a in ({}, archive([]), archive([record(300)])):
        out=monitor.summarize(source(), a, now=NOW)
        assert out["status"]=="attention"
        assert out["archive_recent"] is False


def test_only_logged_attempts_in_previous_day_and_invalid_excluded():
    data=archive([
        record(40),
        record(40), # duplicate is one attempt
        record(1600), # outside 24 hours
        record(8,"ok",0), # malformed successful count
        record(7,"invalid",None),
        record(5,"unavailable",None),
    ])
    out=monitor.summarize(source(),data,now=NOW)
    assert out["logged_attempts_24h"] == 2
    assert out["source_unavailable_24h"] == 1
    assert out["status"] == "attention" # a recent failed attempt is not healthy


def test_workflow_monitors_without_publishing_ship_data_or_blocking_meteo():
    workflow=Path(".github/workflows/update-weather.yml").read_text(encoding="utf-8")
    assert "python ais_stability_monitor.py --data data.json --history ais_history.json" in workflow
    assert "if: always() && steps.weather_data_ready.outcome == 'success'" in workflow
    source_text=Path("ais_stability_monitor.py").read_text(encoding="utf-8")
    assert "source_unavailable_24h" in source_text
    assert "GITHUB_STEP_SUMMARY" in source_text
    assert 'data.get("tools_ais")' in source_text  # Aggregated diagnostics only
