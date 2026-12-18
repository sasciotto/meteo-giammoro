"""Regression guards for read-only historical radar motion diagnostics."""
from radar_track_audit import evaluate

def row(time, lat=38.2, lon=15.5, track="t1", product="SRI",
        association="matched", quality="good"):
    return {"timestamp": time, "lat": lat, "lon": lon, "track_id": track,
            "product": product, "association": association,
            "tracking_quality": quality}

T0 = "2026-12-10T18:00:00+00:00"
T1 = "2026-12-10T18:15:00+00:00"

def test_one_detection_is_not_motion():
    report = evaluate([row(T0)])
    assert report["status"] == "insufficient_verified_pairs"
    assert report["verified_pairs"] == 0

def test_observed_approach_is_not_forecast():
    report = evaluate([row(T0), row(T1, lon=15.45)])
    assert report["verified_pairs"] == 1
    assert report["motions"][0]["tendency"] == "approaching"
    assert report["motions"][0]["classification"] == "historical_pair_not_a_forecast"
    assert "eta" not in report["motions"][0]

def test_no_cross_product_or_track_id_inference():
    assert evaluate([row(T0), row(T1, product="VMI")])["verified_pairs"] == 0
    assert evaluate([row(T0), row(T1, track="t2")])["verified_pairs"] == 0

def test_reject_suspect_ambiguous_and_new_track():
    for association, quality in [("new_track", "good"), ("matched", "suspect"), ("unknown", "good")]:
        result = evaluate([row(T0), row(T1, association=association, quality=quality)])
        assert result["verified_pairs"] == 0

def test_no_motion_from_duplicate_timestamp_or_excessive_speed():
    assert evaluate([row(T0), row(T0, lon=15.45)])["verified_pairs"] == 0
    result = evaluate([row(T0), row(T1, lon=16.5)])
    assert result["rejected_pairs_by_reason"]["implausible_speed"] == 1

def test_missing_invalid_or_naive_times_are_not_observations():
    result = evaluate([row("2026-12-10T18:00:00"), row(T0, lat=float("nan")), row(T1, track="")])
    assert result["valid_observations"] == 0

def test_previous_degraded_or_unknown_never_confirms_motion():
    for quality in ("degraded", "suspect", "unavailable", "unknown", None):
        report = evaluate([row(T0, quality=quality), row(T1, lon=15.45)])
        assert report["verified_pairs"] == 0
        assert report["rejected_pairs_by_reason"]["unreliable_previous_detection"] == 1

def test_observed_previous_good_accepts_matched_next_good():
    report = evaluate([row(T0, association="new_track"), row(T1, lon=15.45)])
    assert report["verified_pairs"] == 1


def test_conflicting_scan_breaks_continuity_without_arbitrary_choice():
    t2 = "2026-12-10T18:30:00+00:00"
    report = evaluate([
        row(T0), row(T1, lon=15.45), row(T1, lon=15.48), row(t2, lon=15.43)
    ])
    assert report["conflicting_scan_times"] == 1
    assert report["verified_pairs"] == 0
    assert report["local_30km"]["pairs_ending_within"] == 0
    identical = evaluate([row(T0), row(T0), row(T1, lon=15.45)])
    assert identical["conflicting_scan_times"] == 0
    assert identical["verified_pairs"] == 1


def test_local_30km_counts_endpoint_crossings_not_weather_events():
    report = evaluate([row(T0, lon=15.69), row(T1, lon=15.62)])
    assert report["verified_pairs"] == 1
    assert report["local_30km"]["entered"] == 1
    assert report["local_30km"]["exited"] == 0
    assert report["local_30km"]["pairs_ending_within"] == 1
    assert report["local_30km"]["approaching_within"] == 1
    assert report["independent_weather_events"] is None
