from weather_consistency_audit import audit


def test_audit_flags_two_frame_confirmed_track_and_bad_sky_provenance():
    data = {
        "meta": {"last_check_iso": "2026-12-10T16:12+01:00"},
        "home_summary": {
            "current": {"sky_estimate": {"status": "model_consensus", "model_count": 4,
                                         "cloud_cover": 50, "spread": 54,
                                         "disagreement": False}},
            "nowcast_simple": {"status": "watch", "detail": "", "indicators": {}},
        },
        "nowcast_tracking": {
            "status": "detected", "age_minutes": 5,
            "motion": {"status": "tracked", "frames": 2, "approaching": True},
            "track_quality": {"status": "degraded"},
            "sri_weak_echoes": [{"distance_km": 5.9, "peak_value": 1.94}],
        },
        "approaching_cells": {
            "count": 1,
            "cells": [{"trajectory_source": "main_track_multi_frame"}],
        },
        "local_precipitation": {
            "point_measurement_available": True,
            "area_values_are_not_point_measurements": True,
        },
    }
    out = audit(data)
    assert out["status"] == "inconsistent"
    assert out["error_count"] == 3
    assert {row["id"] for row in out["checks"] if row["status"] == "error"} == {
        "sky_source", "radar_trajectory", "radar_vs_gauge"
    }
    assert any(row["id"] == "weak_echo" and row["status"] == "warning"
               for row in out["checks"])


def test_audit_accepts_uncertain_but_honest_sky_and_provisional_track():
    data = {
        "home_summary": {
            "current": {"sky_estimate": {"status": "model_consensus", "model_count": 4,
                                         "cloud_cover": 50, "spread": 54,
                                         "disagreement": True}},
            "nowcast_simple": {"status": "watch", "detail": "Eco SRI debole a 5.9 km"},
        },
        "nowcast_tracking": {
            "status": "detected", "age_minutes": 7,
            "motion": {"status": "tracked", "frames": 2, "approaching": True},
            "track_quality": {"status": "degraded"},
            "sri_weak_echoes": [{"distance_km": 5.9, "peak_value": 1.94}],
        },
        "approaching_cells": {"count": 0, "status": "unconfirmed"},
        "local_precipitation": {
            "point_measurement_available": False,
            "area_values_are_not_point_measurements": True,
        },
    }
    out = audit(data)
    assert out["status"] == "needs_review"
    assert out["error_count"] == 0
    assert any(row["id"] == "weak_echo" and row["status"] == "ok"
               for row in out["checks"])


def test_audit_rejects_arrival_with_stale_radar():
    data = {"home_summary": {"nowcast_simple": {"status": "incoming"}},
            "nowcast_tracking": {"status": "detected", "age_minutes": 100}}
    out = audit(data)
    assert "nowcast_freshness" in {
        row["id"] for row in out["checks"] if row["status"] == "error"
    }
