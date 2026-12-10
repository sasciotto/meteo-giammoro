from datetime import datetime, timedelta, timezone

import nowcast_historical_replay as replay


NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def row(name, horizon, *, event=False, forecast=False, watch=False, minute=0, ctx=None):
    issued = NOW + timedelta(minutes=minute)
    verified = issued + timedelta(minutes=horizon)
    result = {
        "key": f"{name}:{horizon}",
        "snapshot_id": name,
        "horizon_minutes": horizon,
        "issued_at": issued.isoformat(),
        "verified_at": verified.isoformat(),
        "predicted_event": forecast,
        "predicted_watch": watch,
        "observed_event": event,
        "outcome": "correct",
        "event_drivers": ["radar_15km"] if event else [],
        "radar_distance_km": 0.1 if event else None,
    }
    if ctx is not None:
        result["issuance_context"] = ctx
    return result


def test_replay_preserves_paired_baseline_and_watch_tradeoff():
    rows = [
        row("fn-watch", 30, event=True, forecast=False, watch=True, minute=0),
        row("tp", 30, event=True, forecast=True, watch=True, minute=15),
        row("fa-watch", 30, event=False, forecast=False, watch=True, minute=30),
        row("tn", 30, event=False, forecast=False, watch=False, minute=45),
    ]
    got = replay.verification_replay({"rows": rows})
    h = got["horizons"]["30"]
    assert got["valid_unique_rows"] == 4
    assert h["operational_baseline"]["true_positive"] == 1
    assert h["operational_baseline"]["false_positive"] == 0
    assert h["recorded_watch_not_an_alarm"]["true_positive"] == 2
    assert h["recorded_watch_not_an_alarm"]["false_positive"] == 1
    assert h["additional_true_positives_if_watch_promoted"] == 1
    assert h["additional_false_positives_if_watch_promoted"] == 1
    assert h["extra_false_positives_per_recovered_case"] == 1.0
    assert h["miss_event_drivers"] == {"radar_15km": 1}


def test_replay_ignores_outcome_radar_as_issuance_weak_echo():
    old = row("historic", 30, event=True, forecast=False, minute=0)
    old["radar_distance_km"] = 2.0  # observation at verification, not issuance
    data = replay.verification_replay({"rows": [old]})
    weak = data["horizons"]["30"]["weak_echo_shadow_15km"]
    assert weak["eligible_issued_snapshots"] == 0
    assert weak["status"] == "insufficient_issuance_features"


def test_replay_requires_issuance_source_and_fresh_sri():
    good = {
        "source": "issuance_only", "radar_product": "SRI", "radar_fresh": True,
        "weak_echo_nearest_km": 12,
    }
    stale = {**good, "radar_fresh": False}
    vmi = {**good, "radar_product": "VMI"}
    rows = [
        row("good", 30, event=True, ctx=good, minute=0),
        row("stale", 30, event=True, ctx=stale, minute=15),
        row("vmi", 30, event=True, ctx=vmi, minute=30),
    ]
    report = replay.verification_replay({"rows": rows})
    shadow = report["horizons"]["30"]["weak_echo_shadow_15km"]
    assert shadow["eligible_issued_snapshots"] == 1
    assert shadow["candidate_same_rows"]["true_positive"] == 1
    assert shadow["baseline_same_rows"]["false_negative"] == 1
    assert shadow["status"] == "insufficient_issuance_features"


def test_replay_rejects_duplicate_and_unverified_issues():
    valid = row("dup", 60, event=False, minute=0)
    duplicate = dict(valid)
    unknown = row("no-data", 60, minute=15)
    unknown["observed_event"] = None
    inconclusive = row("inconclusive", 120, minute=30)
    inconclusive["outcome"] = "inconclusive"
    got = replay.verification_replay({"rows": [valid, duplicate, unknown, inconclusive]})
    assert got["valid_unique_rows"] == 1
    assert got["horizons"]["60"]["operational_baseline"]["true_negative"] == 1
    assert got["horizons"]["120"]["operational_baseline"]["samples"] == 0


def test_centroid_replay_rejects_cross_product_and_flags_large_jump():
    observations = [
        {"product": "SRI", "track_id": "A", "timestamp": NOW.isoformat(),
         "lat": 38.20, "lon": 15.30, "tracking_quality": "good"},
        {"product": "SRI", "track_id": "A",
         "timestamp": (NOW + timedelta(minutes=10)).isoformat(),
         "lat": 38.40, "lon": 15.30, "tracking_quality": "suspect"},
        {"product": "VMI", "track_id": "A",
         "timestamp": (NOW + timedelta(minutes=20)).isoformat(),
         "lat": 38.43, "lon": 15.34, "tracking_quality": "good"},
        {"product": "SRI", "track_id": "B", "timestamp": NOW.isoformat(),
         "lat": 38.21, "lon": 15.31, "tracking_quality": "good"},
    ]
    got = replay.centroid_replay({"observations": observations})
    assert got["unique_tracks"] == 3
    assert got["segments"] == 1
    assert got["segments_gt_90_kmh"] == 1
    assert got["high_speed_unflagged_good"] == 0
    assert got["tracks_one_point"] == 2


def test_build_keeps_threshold_changes_disabled_and_cumulative_separate():
    sample = row("r", 120, event=True, minute=0)
    report = replay.build(
        {"rows": [sample]}, {"observations": []},
        {"summary": {"metric_version": "local-event-v2",
                     "cumulative_by_horizon": {"120": {"samples": 4000}}}},
    )
    assert report["mode"] == "read_only"
    assert report["automatic_threshold_changes"] is False
    assert report["cumulative_reference"]["horizons"]["120"]["samples"] == 4000
    assert report["historical_verification"]["horizons"]["120"]["structural_limit_120m"]


def test_chronological_split_never_uses_future_for_earlier_set():
    cases = [
        row(f"obs{i}", 30, event=i % 5 == 0,
            forecast=i % 7 == 0, watch=i % 3 == 0, minute=i * 15)
        for i in range(30)
    ]
    report = replay.verification_replay({"rows": cases})
    holdout = report["horizons"]["30"]["chronological_split"]
    assert holdout["status"] == "descriptive_only"
    assert holdout["earlier"]["operational"]["samples"] == 21
    assert holdout["later_holdout"]["operational"]["samples"] == 9
