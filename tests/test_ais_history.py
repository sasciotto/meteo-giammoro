"""Regression tests for privacy-preserving AIS aggregate history."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import ais_history_update as history
import site_prepare


NOW = datetime(2026, 12, 6, 4, 0, tzinfo=timezone.utc)


def snapshot(status="ok", count=19, at=None):
    return {
        "schema_version": "1.1",
        "status": status, "recent_count": count,
        "retrieved_at": (at or NOW).isoformat(),
        # Deliberately ensure accidental sensitive input does NOT leak.
        "vessels": [{"mmsi": "247123456", "latitude": 38.25, "longitude": 15.30}],
    }


def test_empty_archive_is_not_backfilled_or_synthesized():
    output = history.update({}, {}, now=NOW)
    assert output["records"] == []
    assert output["retention_days"] == 31
    assert output["nominal_interval_minutes"] == 15
    assert "NON conteggio transiti" in output["metric"]


def test_collect_success_adds_aggregate_only_without_ship_identifiers():
    output = history.update({}, snapshot(), now=NOW)
    assert output["records"] == [{"at": "2026-12-06T04:00Z", "status": "ok", "count": 19}]
    assert "247123456" not in json.dumps(output)
    assert "latitude" not in json.dumps(output)
    assert "vessels" not in json.dumps(output)


def test_failed_and_empty_acquisitions_are_not_zero_vessels():
    failed = history.update({}, snapshot(status="unavailable", count=None), now=NOW)
    empty = history.update({}, snapshot(status="no_recent_positions", count=0), now=NOW)
    assert failed["records"][0]["count"] is None
    assert empty["records"][0]["count"] is None
    assert failed["records"][0]["status"] == "unavailable"
    assert empty["records"][0]["status"] == "no_recent_positions"


def test_valid_positive_sample_wins_over_failed_retry_in_same_minute():
    prev = history.update({}, snapshot(count=24), now=NOW)
    retried = history.update(prev, snapshot(status="unavailable", count=None,
        at=NOW+timedelta(seconds=30)), now=NOW+timedelta(seconds=30))
    assert len(retried["records"]) == 1
    assert retried["records"][0]["count"] == 24


def test_success_upgrades_failed_attempt_in_same_minute():
    prev = history.update({}, snapshot(status="unavailable", count=None), now=NOW)
    result = history.update(prev, snapshot(count=21, at=NOW+timedelta(seconds=20)),
                            now=NOW+timedelta(seconds=20))
    assert len(result["records"]) == 1
    assert result["records"][0]["status"] == "ok"
    assert result["records"][0]["count"] == 21


def test_invalid_and_stale_timestamps_do_not_add_samples():
    assert history.update({}, snapshot(at=NOW-timedelta(days=3)), now=NOW)["records"] == []
    assert history.update({}, snapshot(at=NOW+timedelta(minutes=6)), now=NOW)["records"] == []
    assert history.update({}, {"schema_version": "1.1", "status": "ok",
                               "recent_count": 5, "retrieved_at": "bad"}, now=NOW)["records"] == []


def test_invalid_count_never_creates_false_zero():
    for value in (0, -1, 1.5, True, "15", 10_001, None):
        result = history.update({}, snapshot(count=value), now=NOW)
        assert not result["records"]


def test_archive_retention_and_output_sanitization():
    old = {
        "records": [
            {"at": (NOW-timedelta(days=33)).isoformat(), "status": "ok", "count": 12},
            {"at": (NOW-timedelta(days=3)).isoformat(), "status": "ok", "count": 18,
             "mmsi": "247654321", "lat": 38.2, "name": "PRIVATE"},
            {"at": (NOW-timedelta(days=1)).isoformat(), "status": "unavailable", "count": 0},
        ]
    }
    out = history.update(old, snapshot(status="no_recent_positions", count=0), now=NOW)
    assert len(out["records"]) == 3
    assert out["records"][0]["count"] == 18
    assert out["records"][1]["count"] is None
    assert out["records"][2]["count"] is None
    raw = json.dumps(out)
    assert "PRIVATE" not in raw and "247654321" not in raw and '"lat":' not in raw


def test_no_unsafe_backend_or_ui_changes_in_published_workflow():
    build = site_prepare.transform(Path("index.html").read_text(encoding="utf-8"))
    workflow = Path(".github/workflows/update-weather.yml").read_text(encoding="utf-8")
    ais_ui = Path("ais_ui.js").read_text(encoding="utf-8")
    initial_history = json.loads(Path("ais_history.json").read_text(encoding="utf-8"))
    assert "window.renderAisHistoryPanel" in build
    assert "window.renderAisMeteoPanel" in build
    assert "ais-meteo-chart" in build
    assert "ais-history-chart" in build
    assert "toolsAisHistoryResult" in ais_ui
    assert "python ais_history_update.py --data data.json --history ais_history.json" in workflow
    assert "station_rain_history.json ais_history.json .nojekyll _site/" in workflow
    assert "station_rain_history.json ais_history.json" in workflow
    assert isinstance(initial_history["records"], list)
    # The archive has real historical samples now; never demand an empty production file.
    assert all(
        isinstance(row, dict)
        and set(row).issubset({"at", "status", "count", "weather"})
        and not any(key in row for key in ("mmsi", "latitude", "longitude", "vessels", "name"))
        for row in initial_history["records"]
    )
    assert "id=\"themeToggle\"" in build
