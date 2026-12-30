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
        "source": "issuance_only", "radar_product": "VMI",
        "weak_echo_source_product": "SRI",
        "weak_echo_scan_status": "available", "weak_echo_age_minutes": 5,
        "weak_echo_nearest_km": 12, "weak_echo_peak_mm_h": 1.1,
    }
    stale = {**good, "weak_echo_age_minutes": 80}
    vmi = {**good, "weak_echo_source_product": "VMI"}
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


def issued_sri(*, weak=12.0, peak=1.1, age=5, product="VMI",
               coverage="available", quality="good", frames=3):
    return {
        "source": "issuance_only",
        "radar_product": product,
        "weak_echo_source_product": "SRI",
        "weak_echo_scan_status": coverage,
        "weak_echo_age_minutes": age,
        "weak_echo_nearest_km": weak,
        "weak_echo_peak_mm_h": peak,
        "trajectory_quality": quality,
        "trajectory_frames": frames,
    }


def test_shadow_compares_same_30min_cases_and_vmi_primary_can_have_sri_scan():
    rows = [
        row("hit", 30, event=True, forecast=True, minute=0, ctx=issued_sri(weak=None, peak=None)),
        row("recovered", 30, event=True, forecast=False, minute=15, ctx=issued_sri(weak=11)),
        row("false-positive", 30, event=False, forecast=False, minute=30, ctx=issued_sri(weak=13)),
        row("quiet", 30, event=False, forecast=False, minute=45, ctx=issued_sri(weak=None, peak=None)),
        row("miss-with-no-echo", 30, event=True, forecast=False, minute=60, ctx=issued_sri(weak=None, peak=None)),
    ]
    got = replay.radar_shadow_experiment(rows)["horizons"]["30"]
    assert got["status"] == "insufficient_issuance_data"
    assert got["eligible_sri_scans"] == 5
    assert got["eligible_with_weak_echo"] == 2
    assert got["eligible_verified_no_weak_echo"] == 3
    assert got["strategies"]["operational_baseline"]["whole_eligible_cohort"]["true_positive"] == 1
    assert got["strategies"]["baseline_plus_weak_10km"]["whole_eligible_cohort"]["true_positive"] == 1
    expanded = got["strategies"]["baseline_plus_weak_15km"]["whole_eligible_cohort"]
    assert expanded["true_positive"] == 2
    assert expanded["false_positive"] == 1
    assert got["strategies"]["baseline_plus_weak_15km"]["holdout_extra_vs_baseline"]["additional_true_positives"] == 0
    assert got["chronological_split"]["status"] == "insufficient_distinct_issuance_times"


def test_shadow_no_coverage_is_not_interpreted_as_dry_observation():
    rows = [
        row("missing", 30, event=True, minute=0, ctx=issued_sri(coverage="unavailable")),
        row("old", 30, event=True, minute=15, ctx=issued_sri(age=38)),
        row("legacy", 30, event=True, minute=30, ctx={"radar_product": "SRI"}),
        row("fresh-empty", 30, event=False, minute=45, ctx=issued_sri(weak=None, peak=None)),
        row("misnamed", 30, event=False, minute=60, ctx={
            **issued_sri(weak=2), "weak_echo_source_product": "VMI"
        }),
    ]
    got = replay.radar_shadow_experiment(rows)["horizons"]["30"]
    assert got["eligible_sri_scans"] == 1
    assert got["eligible_verified_no_weak_echo"] == 1
    assert got["excluded"]["sri_scan_unavailable_or_failed"] == 1
    assert got["excluded"]["sri_scan_stale_or_undated"] == 1
    assert got["excluded"]["no_independent_sri_scan_metadata"] == 1
    assert got["excluded"]["legacy_without_issuance_context"] == 1


def test_shadow_uses_only_issuance_features_not_future_radar_or_driver():
    case = row("precursor", 60, event=True, forecast=False, minute=0,
               ctx=issued_sri(weak=22, peak=0.9))
    future = dict(case)
    future["radar_distance_km"] = 0.1
    future["event_drivers"] = ["radar_15km"]
    baseline = replay.radar_shadow_experiment([case])["horizons"]["60"]["strategies"]
    after = replay.radar_shadow_experiment([future])["horizons"]["60"]["strategies"]
    assert baseline == after
    assert after["baseline_plus_weak_20km"]["whole_eligible_cohort"]["true_positive"] == 0
    assert after["baseline_plus_weak_30km"]["whole_eligible_cohort"]["true_positive"] == 1


def test_shadow_quality_gating_is_distinct_from_distance_only():
    rows = [
        row("good", 30, event=True, minute=0, ctx=issued_sri(weak=8, frames=3, quality="good")),
        row("degraded", 30, event=False, minute=15,
            ctx=issued_sri(weak=8, frames=2, quality="degraded")),
    ]
    strategies = replay.radar_shadow_experiment(rows)["horizons"]["30"]["strategies"]
    loose = strategies["baseline_plus_weak_15km"]["whole_eligible_cohort"]
    strict = strategies["baseline_plus_weak_15km_track_good"]["whole_eligible_cohort"]
    assert loose["true_positive"] == strict["true_positive"] == 1
    assert loose["false_positive"] == 1
    assert strict["false_positive"] == 0


def test_shadow_holdout_purges_overlap_and_never_promotes_strategy():
    cohort = [
        row(f"obs{i}", 30, event=i % 4 == 0, forecast=False,
            minute=i * 180, ctx=issued_sri(
                weak=7 if i % 4 == 0 else None,
                peak=1.2 if i % 4 == 0 else None,
            ))
        for i in range(200)
    ]
    report = replay.radar_shadow_experiment(cohort)
    group = report["horizons"]["30"]
    split = group["chronological_split"]
    assert group["status"] == "exploratory_sample_mature_not_validated"
    assert split["train_rows"] >= 120
    assert split["holdout_rows"] >= 50
    assert split["holdout_event_samples"] >= 10
    assert split["embargo_minutes"] == 120
    assert report["status"] == "collecting"  # 60 min horizon is still empty
    assert report["recommended_operational_strategy"] is None
    assert report["automatic_threshold_changes"] is False


def test_shadow_strategies_identical_across_overlapping_horizons_if_same_issued_features():
    rows = [
        row("same-issue", h, event=(h == 30), forecast=False,
            minute=0, ctx=issued_sri(weak=5, peak=1.1))
        for h in (30, 60)
    ]
    output = replay.radar_shadow_experiment(rows)
    assert output["horizons"]["30"]["eligible_sri_scans"] == 1
    assert output["horizons"]["60"]["eligible_sri_scans"] == 1
    assert output["horizons"]["30"]["strategies"]["baseline_plus_weak_10km"]["whole_eligible_cohort"]["true_positive"] == 1
    assert output["horizons"]["60"]["strategies"]["baseline_plus_weak_10km"]["whole_eligible_cohort"]["false_positive"] == 1

def test_error_clusters_count_repeated_verifications_once_per_temporal_group():
    rows = [
        row("miss-a", 30, event=True, forecast=False, watch=True, minute=0),
        row("miss-b", 30, event=True, forecast=False, watch=False, minute=15),
        row("miss-c", 30, event=True, forecast=False, watch=True, minute=150),
        row("false-a", 30, event=False, forecast=True, minute=30),
        row("false-b", 30, event=False, forecast=True, minute=45),
    ]
    info = replay.verification_replay({"rows": rows})["horizons"]["30"]["error_clusters"]
    assert info["scope"] == "verification_clusters_not_independent_storms"
    assert info["categories"]["miss"]["sample_count"] == 3
    assert info["categories"]["miss"]["temporal_clusters"] == 2
    assert info["categories"]["miss"]["cluster_lengths"] == [2, 1]
    assert info["categories"]["false_alarm"]["sample_count"] == 2
    assert info["categories"]["false_alarm"]["temporal_clusters"] == 1
    assert info["categories"]["miss"]["clusters_with_watch_at_issuance"] == 2


def test_error_clusters_do_not_mix_horizons_or_invent_independent_events():
    same_period = [
        row("miss30", 30, event=True, minute=0),
        row("false60", 60, forecast=True, minute=0),
    ]
    report = replay.verification_replay({"rows": same_period})["horizons"]
    assert report["30"]["error_clusters"]["categories"]["false_alarm"]["sample_count"] == 0
    assert report["60"]["error_clusters"]["categories"]["miss"]["sample_count"] == 0

def test_issuance_radar_episode_groups_use_only_issue_time_scans():
    first = row("miss-with-sri", 30, event=True, minute=0,
                ctx=issued_sri(weak=11, peak=1.2))
    nearby = row("miss-no-sri", 30, event=True, minute=15,
                 ctx=issued_sri(coverage="unavailable"))
    later = row("miss-old-scan", 30, event=True, minute=180,
                ctx=issued_sri(age=38, weak=6))
    false_alarm = row("false-positive", 30, forecast=True, minute=30,
                      ctx=issued_sri(weak=28, peak=1))
    info = replay.verification_replay({
        "rows": [first, nearby, later, false_alarm]
    })["horizons"]["30"]["issuance_radar_by_episode"]
    miss = info["categories"]["miss"]
    assert info["scope"] == "verified_outcomes_grouped_by_time_with_issuance_sri_only"
    assert miss["temporal_clusters"] == 2
    assert miss["clusters_with_valid_issuance_sri"] == 1
    assert miss["clusters_without_valid_issuance_sri"] == 1
    assert miss["clusters_weak_echo_15km"] == 1
    assert info["categories"]["false_alarm"]["clusters_weak_echo_15km"] == 0
    assert info["categories"]["false_alarm"]["clusters_weak_echo_30km"] == 1


def test_future_radar_and_event_drivers_cannot_create_issuance_precursors():
    sample = row("not-issued", 60, event=True, minute=0)
    sample["radar_distance_km"] = 2
    sample["event_drivers"] = ["radar_15km"]
    baseline = replay._cluster_issuance_radar([sample])
    future = dict(sample, radar_distance_km=0.1, event_drivers=["lightning_20km"])
    assert replay._cluster_issuance_radar([future]) == baseline
    assert baseline["categories"]["miss"]["clusters_with_valid_issuance_sri"] == 0

def test_issuance_comparison_reports_no_positive_events_instead_of_claiming_skill():
    dry = row("dry-issued", 30, minute=0, ctx=issued_sri(weak=None, peak=None))
    miss = row("miss-without-issued-sri", 30, event=True, minute=120)
    report = replay.verification_replay({"rows": [dry, miss]})["horizons"]["30"]["issuance_radar_by_episode"]
    assert report["eligible_issuance_rows"] == 1
    assert report["eligible_positive_rows"] == 0
    assert report["eligible_negative_rows"] == 1
    assert report["precursor_comparison_status"] == "no_positive_events_with_valid_issued_radar"
    assert report["operational_change_permitted"] is False


def test_issuance_comparison_requires_both_event_and_non_event():
    event = row("issued-event", 60, event=True, minute=0,
                ctx=issued_sri(weak=11, peak=1.2))
    report = replay._cluster_issuance_radar([event])
    assert report["precursor_comparison_status"] == "no_negative_events_with_valid_issued_radar"
    assert report["eligible_positive_rows"] == 1
    assert report["operational_change_permitted"] is False


def test_120min_episode_replay_uses_issuance_only_and_keeps_operational_disabled():
    cases = [
        row("miss120", 120, event=True, minute=0, ctx=issued_sri(weak=11)),
        row("stale120", 120, event=True, minute=180, ctx=issued_sri(weak=5, age=80)),
        row("dry120", 120, minute=360, ctx=issued_sri(weak=None, peak=None)),
    ]
    report = replay.verification_replay({"rows": cases})["horizons"]["120"]
    info = report["issuance_radar_by_episode"]
    assert info["eligible_issuance_rows"] == 2
    assert info["eligible_positive_rows"] == 1
    assert info["eligible_negative_rows"] == 1
    assert info["categories"]["miss"]["temporal_clusters"] == 2
    assert info["categories"]["miss"]["clusters_with_valid_issuance_sri"] == 1
    assert info["categories"]["miss"]["clusters_weak_echo_15km"] == 1
    assert info["operational_change_permitted"] is False
    assert report["structural_limit_120m"]
    assert "120" not in replay.radar_shadow_experiment(cases)["horizons"]


def test_shadow_excludes_earlier_issuances_with_late_verification():
    rows = [
        row(f"obs{i}", 120, event=i == 0, forecast=False,
            minute=i * 180, ctx=issued_sri())
        for i in range(10)
    ]
    cutoff = NOW + timedelta(minutes=7 * 180)
    rows[0]["verified_at"] = (cutoff + timedelta(minutes=15)).isoformat()
    rows[1]["verified_at"] = cutoff.isoformat()
    report = replay.radar_shadow_experiment(rows, horizons=(120,))
    horizon = report["horizons"]["120"]
    split = horizon["chronological_split"]
    assert split["cutoff_utc"] == cutoff.isoformat(timespec="seconds")
    assert split["train_rows"] == 5
    assert split["holdout_rows"] == 3
    assert split["purged_rows"] == 2
    assert horizon["eligible_sri_scans"] == 10
    assert report["policy"]["training_outcomes_verified_before_cutoff"] is True
    assert report["automatic_threshold_changes"] is False


def test_largest_error_clusters_report_dates_and_only_issuance_sri():
    ctx = issued_sri(weak=10, age=5)
    stale = {**ctx, "weak_echo_age_minutes": 36}
    rows = [row("a", 120, event=True, minute=0, ctx=stale),
            row("b", 120, event=True, minute=15, ctx=ctx),
            row("c", 120, event=True, minute=150)]
    result = replay.verification_replay({"rows": rows})
    groups = result["horizons"]["120"]["error_clusters"]["categories"]["miss"]["largest_clusters"]
    assert groups[0] == {
        "first_verified_at": rows[0]["verified_at"],
        "last_verified_at": rows[1]["verified_at"],
        "samples": 2, "valid_issuance_sri_samples": 1,
        "weak_echo_within_30km_samples": 1,
    }
    assert groups[1]["valid_issuance_sri_samples"] == 0
    assert groups[1]["samples"] == 1
