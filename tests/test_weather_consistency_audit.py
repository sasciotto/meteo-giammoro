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


def test_generic_echo_mention_does_not_count_as_disclosed_nearby_weak_echo():
    import weather_consistency_audit as audit
    data = {
        "home_summary": {
            "current": {"sky_estimate": {"status": "unavailable"}},
            "nowcast_simple": {
                "status": "watch", "text": "Eco radar disponibile",
                "detail": "Riflettività presente", "indicators": {},
            },
        },
        "nowcast_tracking": {
            "status": "detected", "age_minutes": 8,
            "sri_weak_echoes": [{"distance_km": 5.9, "peak_value": 1.94}],
        },
        "approaching_cells": {"status": "none", "count": 0},
        "local_precipitation": {"point_measurement_available": False},
    }
    result = audit.audit(data)
    weak = next(row for row in result["checks"] if row["id"] == "weak_echo")
    assert weak["status"] == "warning"
    data["home_summary"]["nowcast_simple"]["detail"] = "Eco SRI debole a circa 6 km, non tracciabile"
    weak = next(row for row in audit.audit(data)["checks"] if row["id"] == "weak_echo")
    assert weak["status"] == "ok"

def test_audit_marks_local_radar_area_difference_and_unknown_official_alert():
    data = {
        "local_precipitation": {
            "point_measurement_available": False,
            "area_values_are_not_point_measurements": True,
            "radar": {"sri": {"5": {"point": 0.49, "max": 8.73}}},
        },
        "primary_station": {
            "status": "test", "excluded_from_analysis": True,
        },
        "alert": {
            "regional_status": "unavailable", "regional_error_class": "SSLError",
            "level_class": "unknown",
        },
    }
    result = audit(data)
    checks = {item["id"]: item for item in result["checks"]}
    assert checks["point_vs_area"]["status"] == "warning"
    assert checks["primary_station"]["status"] == "warning"
    assert checks["regional_alert"]["status"] == "warning"
    assert checks["official_alert_uncertain"]["status"] == "warning"
    assert result["error_count"] == 0


def test_audit_blocks_test_station_included_in_analysis():
    report = audit({"primary_station": {"status": "test", "excluded_from_analysis": False}})
    assert any(item["id"] == "primary_station" and item["status"] == "error"
               for item in report["checks"])
