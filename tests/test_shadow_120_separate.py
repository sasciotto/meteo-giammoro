from nowcast_historical_replay import radar_shadow_experiment


def test_120_shadow_is_separate_and_read_only():
    original = radar_shadow_experiment([])
    extended = radar_shadow_experiment([], horizons=(120,))
    assert set(original["horizons"]) == {"30", "60"}
    assert set(extended["horizons"]) == {"120"}
    assert extended["horizons"]["120"]["status"] == "insufficient_issuance_data"
    assert extended["automatic_threshold_changes"] is False
    assert extended["recommended_operational_strategy"] is None
    assert extended["policy"]["holdout_embargo_minutes"] == 120


def test_120_report_pairs_only_eligible_issuance_scans():
    from datetime import datetime, timedelta, timezone
    from nowcast_historical_replay import build

    start = datetime(2026, 1, 1, tzinfo=timezone.utc)

    def row(i, horizon, observed, predicted, age=10):
        issued = start + timedelta(hours=i)
        return {
            "snapshot_id": f"fixture-{i}",
            "horizon_minutes": horizon,
            "issued_at": issued.isoformat(),
            "verified_at": (issued + timedelta(minutes=horizon)).isoformat(),
            "predicted_event": predicted,
            "predicted_watch": predicted,
            "observed_event": observed,
            "issuance_context": {
                "source": "issuance_only",
                "weak_echo_source_product": "SRI",
                "weak_echo_scan_status": "available",
                "weak_echo_age_minutes": age,
                "weak_echo_nearest_km": 10,
                "weak_echo_peak_mm_h": 0.5,
            },
        }

    rows = [
        row(0, 120, True, False),
        row(1, 120, False, False),
        row(2, 120, True, True),
        row(3, 120, True, False, age=60),
        row(0, 30, True, True),
        row(0, 60, False, False),
    ]
    report = build({"rows": rows}, {})
    assert set(report["radar_shadow_30_60"]["horizons"]) == {"30", "60"}
    shadow = report["radar_shadow_120"]["horizons"]["120"]
    assert shadow["all_verified_rows"] == 4
    assert shadow["eligible_sri_scans"] == 3
    assert shadow["excluded"] == {"sri_scan_stale_or_undated": 1}
    baseline = shadow["strategies"]["operational_baseline"]["whole_eligible_cohort"]
    candidate = shadow["strategies"]["baseline_plus_weak_15km"]["whole_eligible_cohort"]
    assert baseline["samples"] == candidate["samples"] == 3
    assert baseline["true_positive"] == 1
    assert candidate["true_positive"] == 2
    assert candidate["false_positive"] == 1
    assert shadow["status"] == "insufficient_issuance_data"
