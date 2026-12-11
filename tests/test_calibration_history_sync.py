from calibration_history_sync import build


def sample(snapshot="test-1", horizon=30, event=True, context=True):
    row = {
        "snapshot_id": snapshot, "horizon_minutes": horizon,
        "issued_at": "2026-12-11T09:00:00+00:00",
        "verified_at": "2026-12-11T09:35:00+00:00",
        "outcome": "missed_event", "predicted_event": False,
        "predicted_watch": True, "observed_event": event,
        "observation": {"radar_distance_km": 10, "radar_fresh": True,
                        "event_drivers": ["radar_15km"]},
        "issuance_context": {"source": "issuance_only", "weak_echo_nearest_km": 18}
        if context else None,
    }
    return row


def test_append_new_verified_row_and_preserve_issued_evidence():
    result, info = build({"rows": []}, {"results": [sample()]}, updated_at="fixed")
    assert info["added"] == 1
    assert result["rows"][0]["issuance_context"]["weak_echo_nearest_km"] == 18
    assert result["rows"][0]["radar_distance_km"] == 10


def test_idempotent_and_no_future_inference_of_issuance():
    first, _ = build({"rows": []}, {"results": [sample(context=False)]}, updated_at="fixed")
    second, info = build(first, {"results": [sample(context=False)]}, updated_at="fixed")
    assert second["rows"] == first["rows"]
    assert info["added"] == 0
    assert "issuance_context" not in second["rows"][0]


def test_only_genuine_issued_context_can_backfill():
    first, _ = build({}, {"results": [sample(context=False)]})
    second, stats = build(first, {"results": [sample()]})
    assert stats["issuance_context_backfilled"] == 1
    assert second["rows"][0]["issuance_context"]["source"] == "issuance_only"


def test_reject_inconclusive_and_naive_time_and_malformed_bool():
    bad = [dict(sample(), outcome="inconclusive"),
           dict(sample(), issued_at="2026-12-11T09:00:00"),
           dict(sample(), predicted_event="false")]
    result, info = build({}, {"results": bad})
    assert info["added"] == 0
    assert result["rows"] == []


def test_keeps_distinct_horizons_and_existing_history():
    a, _ = build({}, {"results": [sample("one", 30), sample("one", 60)]})
    b, report = build(a, {"results": [sample("two", 30)]})
    assert report["added"] == 1
    assert len(b["rows"]) == 3
