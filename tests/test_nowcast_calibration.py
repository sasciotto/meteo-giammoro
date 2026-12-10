from nowcast_calibration import build_report, update


def _row(snapshot, horizon, predicted, observed, watch=False, reason=None, driver=None):
    return {
        "snapshot_id": snapshot,
        "issued_at": "2026-10-31T08:00:00+00:00",
        "verified_at": "2026-10-31T10:00:00+00:00",
        "horizon_minutes": horizon,
        "outcome": "correct",
        "predicted_event": predicted,
        "predicted_watch": watch,
        "observed_event": observed,
        "prediction_reasons": [reason] if reason else [],
        "watch_reasons": ["watch radar"] if watch else [],
        "observation": {"event_drivers": [driver] if driver else [], "radar_distance_km": 10.0},
    }


def test_update_deduplicates_snapshot_horizon_and_preserves_history():
    verification = {"updated_at": "2026-10-31T10:00:00+00:00", "results": [_row("a", 30, True, True, reason="radar")]}
    history = {"rows": [{"key": "old:60", "snapshot_id": "old", "verified_at": "2026-10-30T10:00:00+00:00", "horizon_minutes": 60, "predicted_event": False, "predicted_watch": False, "observed_event": False, "prediction_reasons": [], "watch_reasons": [], "event_drivers": []}]}
    payload, report = update(verification, history)
    assert len(payload["rows"]) == 2
    assert report["overall"]["true_positive"] == 1
    assert report["overall"]["true_negative"] == 1


def test_report_keeps_probability_uncalibrated_and_exposes_diagnostics():
    rows = []
    for i in range(20):
        rows.append({"key": f"tp{i}:30", "horizon_minutes": 30, "predicted_event": True, "predicted_watch": True, "observed_event": True, "prediction_reasons": ["radar vicino"], "watch_reasons": ["watch radar"], "event_drivers": ["radar_15km"]})
    rows.append({"key": "fp:30", "horizon_minutes": 30, "predicted_event": True, "predicted_watch": True, "observed_event": False, "prediction_reasons": ["radar vicino"], "watch_reasons": ["watch radar"], "event_drivers": []})
    report = build_report(rows, "2026-10-31T10:00:00+00:00")
    assert report["status"] == "calibration_ready"
    assert "probabilita' calibrata" in report["note"]
    assert report["diagnostics"]["prediction_reasons_true_positive"]["radar vicino"] == 20
    assert report["diagnostics"]["watch"]["false_positive_samples"] == 1


def test_update_uses_cumulative_event_count_only_for_maturity_status():
    verification = {
        "updated_at": "2026-10-31T10:00:00+00:00",
        "summary": {"cumulative_event_metrics": {"event_samples": 48}},
        "results": [_row("a", 30, False, True, driver="lightning_20km")],
    }
    _, report = update(verification, {})
    assert report["status"] == "calibration_ready"
    assert report["cumulative_event_samples_reference"] == 48
    assert report["dataset_event_samples"] == 1
    assert report["overall"]["event_samples"] == 1


def test_compact_keeps_issuance_precursors_separate_from_verification_radar():
    from nowcast_calibration import _compact
    row = _row("a", 30, False, True, driver="radar_15km")
    row["issuance_context"] = {
        "source": "issuance_only", "radar_product": "SRI",
        "radar_status": "detected", "radar_fresh": True,
        "radar_age_minutes": 7, "weak_echo_nearest_km": 11.5,
        "weak_echo_peak_mm_h": 1.2, "trajectory_frames": 2,
    }
    row["observation"]["radar_fresh"] = False
    row["observation"]["radar_distance_km"] = 2.0
    compact = _compact(row)
    assert compact["issuance_context"]["weak_echo_nearest_km"] == 11.5
    assert compact["issuance_context"]["radar_age_minutes"] == 7
    assert compact["verification_radar_fresh"] is False
    assert compact["radar_distance_km"] == 2.0


def test_historical_row_without_issuance_data_cannot_infer_precursors_from_outcome():
    from nowcast_calibration import _compact
    row = _row("legacy", 60, False, True, driver="radar_15km")
    row["observation"]["radar_distance_km"] = 3.0
    compact = _compact(row)
    assert compact["issuance_context"] is None


def test_compact_keeps_independent_sri_scan_coverage_metadata():
    from nowcast_calibration import _compact
    row = _row("sri-vmi", 30, False, False)
    row["issuance_context"] = {
        "source": "issuance_only", "radar_product": "VMI",
        "weak_echo_source_product": "SRI",
        "weak_echo_scan_status": "available",
        "weak_echo_age_minutes": 7,
        "weak_echo_nearest_km": None,
    }
    context = _compact(row)["issuance_context"]
    assert context["radar_product"] == "VMI"
    assert context["weak_echo_source_product"] == "SRI"
    assert context["weak_echo_scan_status"] == "available"
    assert context["weak_echo_nearest_km"] is None
