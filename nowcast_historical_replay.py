#!/usr/bin/env python3
"""Replay descrittivo del nowcasting, senza modifiche operative.

Rilegge previsioni emesse *prima* della verifica e associazioni storiche di
centroidi. Nessun campo osservato al momento della verifica viene usato come
precursore: radar_distance_km e event_drivers nell'archivio sono esiti ex-post.
Non sostituisce un replay dei raster SRI originali o una validazione al suolo.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

HORIZONS = (30, 60, 120)
MIN_EVENTS_FOR_SHADOW = 30
MIN_NON_EVENTS_FOR_SHADOW = 100
MIN_TEST_EVENTS = 10
CENTER = (38.2018, 15.31816)


def _dt(value: Any) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00")) if value else None
        if dt is None:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def _num(value: Any) -> float | None:
    try:
        if value is None or value == "" or isinstance(value, bool):
            return None
        n = float(value)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError):
        return None


def _pct(a: int, b: int) -> float | None:
    return round(a * 100.0 / b, 1) if b else None


def _metrics(rows: list[dict], field: str) -> dict:
    tp = sum(1 for r in rows if r[field] and r["observed_event"])
    fp = sum(1 for r in rows if r[field] and not r["observed_event"])
    tn = sum(1 for r in rows if not r[field] and not r["observed_event"])
    fn = sum(1 for r in rows if not r[field] and r["observed_event"])
    return {
        "samples": len(rows),
        "event_samples": tp + fn,
        "true_positive": tp,
        "false_positive": fp,
        "true_negative": tn,
        "false_negative": fn,
        "pod_percent": _pct(tp, tp + fn),
        "precision_percent": _pct(tp, tp + fp),
        "far_percent": _pct(fp, tp + fp),
        "csi_percent": _pct(tp, tp + fp + fn),
    }


def _verified_rows(raw: list) -> list[dict]:
    """Deduplicate by snapshot/horizon, without inventing outcomes."""
    out: dict[str, dict] = {}
    for row in raw:
        if not isinstance(row, dict):
            continue
        if (row.get("horizon_minutes") not in HORIZONS
            or row.get("outcome") == "inconclusive"
            or not all(isinstance(row.get(k), bool)
                       for k in ("predicted_event", "predicted_watch", "observed_event"))):
            continue
        issued = _dt(row.get("issued_at"))
        verified = _dt(row.get("verified_at"))
        if issued is None or verified is None or verified <= issued:
            continue
        key = str(row.get("snapshot_id") or row.get("key") or "")
        if not key:
            continue
        identity = key + ":" + str(row["horizon_minutes"])
        existing = out.get(identity)
        if existing is None or (_dt(existing.get("verified_at")) or verified) <= verified:
            out[identity] = row
    return sorted(out.values(), key=lambda r: (
        _dt(r.get("issued_at")) or datetime.min.replace(tzinfo=timezone.utc),
        r["horizon_minutes"], str(r.get("snapshot_id"))
    ))


def _episodes(rows: list[dict]) -> dict:
    """Group overlapping verification positives; groups are NOT independent storms."""
    positives = sorted(
        (r for r in rows if r["observed_event"] and _dt(r.get("verified_at"))),
        key=lambda r: _dt(r["verified_at"]),
    )
    groups: list[list[dict]] = []
    for row in positives:
        if not groups:
            groups.append([row])
            continue
        old = _dt(groups[-1][-1]["verified_at"])
        new = _dt(row["verified_at"])
        if old is not None and new is not None and new - old <= timedelta(minutes=45):
            groups[-1].append(row)
        else:
            groups.append([row])
    return {
        "verification_positive_clusters_45m": len(groups),
        "clusters_with_operational_signal": sum(
            any(r["predicted_event"] for r in group) for group in groups
        ),
        "clusters_with_watch_signal": sum(
            any(r["predicted_watch"] for r in group) for group in groups
        ),
        "note": "Cluster temporali di verifiche positive, non conteggio certificato di eventi meteo indipendenti.",
    }


def _error_episode_clusters(rows: list[dict], gap_minutes: int = 45) -> dict:
    """Describe grouped misses/false alarms without claiming independent storms.

    Group by outcome and verification time, per horizon. Do not mix different
    lead times or compare counts to the sample-level cumulative denominator.
    """
    categories = {
        "miss": lambda r: r["observed_event"] and not r["predicted_event"],
        "false_alarm": lambda r: r["predicted_event"] and not r["observed_event"],
    }
    output = {}
    for kind, predicate in categories.items():
        relevant = sorted(
            (r for r in rows if predicate(r) and _dt(r.get("verified_at"))),
            key=lambda r: _dt(r["verified_at"]),
        )
        groups = []
        for item in relevant:
            stamp = _dt(item["verified_at"])
            if not groups or stamp - _dt(groups[-1][-1]["verified_at"]) > timedelta(minutes=gap_minutes):
                groups.append([item])
            else:
                groups[-1].append(item)
        # A bounded, reproducible list lets operators identify the episodes
        # worth replaying. Membership is ex-post; precursors remain issuance-only.
        largest = []
        for group in sorted(groups, key=len, reverse=True)[:10]:
            contexts = [ctx for row in group if (ctx := _issued_sri_weak_scan(row)) is not None]
            weak_distances = [_weak_distance(ctx) for ctx in contexts]
            largest.append({
                "first_verified_at": group[0]["verified_at"],
                "last_verified_at": group[-1]["verified_at"],
                "samples": len(group),
                "valid_issuance_sri_samples": len(contexts),
                "weak_echo_within_30km_samples": sum(d is not None and d <= 30 for d in weak_distances),
            })
        output[kind] = {
            "largest_clusters": largest,
            "sample_count": len(relevant),
            "temporal_clusters": len(groups),
            "cluster_lengths": [len(group) for group in groups],
            "clusters_with_watch_at_issuance": sum(
                any(r["predicted_watch"] for r in group) for group in groups
            ),
        }
    return {
        "gap_minutes": gap_minutes,
        "categories": output,
        "scope": "verification_clusters_not_independent_storms",
        "note": "Raggruppamento descrittivo di verifiche sovrapposte, non conteggio certificato di eventi indipendenti né validazione al suolo.",
    }


def _cluster_issuance_radar(rows: list[dict], gap_minutes: int = 45) -> dict:
    """Summarize SRI evidence recorded at issuance, grouped by error episode.

    Verification radar fields, observed drivers and eventual outcomes determine
    case membership only; they are NEVER used to generate a precursor signal.
    """
    categories = {
        "miss": lambda r: r["observed_event"] and not r["predicted_event"],
        "false_alarm": lambda r: r["predicted_event"] and not r["observed_event"],
        "hit": lambda r: r["observed_event"] and r["predicted_event"],
        "correct_quiet": lambda r: not r["observed_event"] and not r["predicted_event"],
    }
    output = {}
    for kind, predicate in categories.items():
        relevant = sorted(
            (r for r in rows if predicate(r) and _dt(r.get("verified_at"))),
            key=lambda r: _dt(r["verified_at"]),
        )
        groups = []
        for record in relevant:
            stamp = _dt(record["verified_at"])
            if not groups or stamp - _dt(groups[-1][-1]["verified_at"]) > timedelta(minutes=gap_minutes):
                groups.append([record])
            else:
                groups[-1].append(record)
        examined = 0
        with_weak_15 = 0
        with_weak_30 = 0
        with_good_track = 0
        missing_issuance = 0
        representative = []
        for group in groups:
            eligible = [r for r in group if _issued_sri_weak_scan(r) is not None]
            if not eligible:
                missing_issuance += 1
                continue
            examined += 1
            near15 = any(
                (d := _weak_distance(r["issuance_context"])) is not None and d <= 15
                for r in eligible
            )
            near30 = any(
                (d := _weak_distance(r["issuance_context"])) is not None and d <= 30
                for r in eligible
            )
            good = any(
                (d := _weak_distance(r["issuance_context"])) is not None and d <= 15
                and r["issuance_context"].get("trajectory_quality") == "good"
                and (_num(r["issuance_context"].get("trajectory_frames")) or 0) >= 3
                for r in eligible
            )
            with_weak_15 += int(near15)
            with_weak_30 += int(near30)
            with_good_track += int(good)
            if len(representative) < 3:
                representative.append({
                    "start_verified_at": group[0]["verified_at"],
                    "sample_count": len(group),
                    "eligible_issued_scans": len(eligible),
                    "weak_echo_within_15km": near15,
                    "weak_echo_within_30km": near30,
                    "weak_15km_with_good_track": good,
                })
        output[kind] = {
            "sample_count": len(relevant),
            "temporal_clusters": len(groups),
            "clusters_with_valid_issuance_sri": examined,
            "clusters_without_valid_issuance_sri": missing_issuance,
            "clusters_weak_echo_15km": with_weak_15,
            "clusters_weak_echo_30km": with_weak_30,
            "clusters_weak_15km_good_track": with_good_track,
            "examples": representative,
        }
    # A missing issuance scan is not evidence that the echo was absent.
    eligible_rows = [r for r in rows if _issued_sri_weak_scan(r) is not None]
    eligible_events = sum(r["observed_event"] for r in eligible_rows)
    eligible_non_events = len(eligible_rows) - eligible_events
    comparison_status = (
        "insufficient_issued_radar_coverage" if not eligible_rows
        else "no_positive_events_with_valid_issued_radar" if not eligible_events
        else "no_negative_events_with_valid_issued_radar" if not eligible_non_events
        else "descriptive_comparison_only"
    )
    return {
        "status": "descriptive_only",
        "scope": "verified_outcomes_grouped_by_time_with_issuance_sri_only",
        "gap_minutes": gap_minutes,
        "eligible_issuance_rows": len(eligible_rows),
        "eligible_positive_rows": eligible_events,
        "eligible_negative_rows": eligible_non_events,
        "precursor_comparison_status": comparison_status,
        "operational_change_permitted": False,
        "categories": output,
        "note": (
            "Un cluster ha un precursore se almeno una sua emissione lo registra: "
            "non prova un preavviso all'inizio dell'episodio e non misura skill. "
            "Confrontare la skill solo su righe appaiate nei report radar_shadow_30_60 e radar_shadow_120; "
            "gli eventi sono proxy territoriali, non conferme pluviometriche."
        ),
    }


def _holdout(rows: list[dict]) -> dict:
    if not rows:
        return {"status": "unavailable"}
    unique_times = sorted({_dt(r["issued_at"]) for r in rows if _dt(r["issued_at"])})
    if len(unique_times) < 10:
        return {"status": "insufficient_issuance_times"}
    # Fixed chronological split; no random leakage between adjacent snapshots.
    cutoff = unique_times[min(len(unique_times) - 1, max(1, int(len(unique_times) * 0.7)))]
    early = [r for r in rows if _dt(r["issued_at"]) < cutoff]
    late = [r for r in rows if _dt(r["issued_at"]) >= cutoff]
    return {
        "status": "descriptive_only",
        "cutoff_utc": cutoff.isoformat(timespec="seconds"),
        "earlier": {
            "operational": _metrics(early, "predicted_event"),
            "watch": _metrics(early, "predicted_watch"),
        },
        "later_holdout": {
            "operational": _metrics(late, "predicted_event"),
            "watch": _metrics(late, "predicted_watch"),
        },
        "note": "Partizione cronologica descrittiva; nessuna soglia è addestrata o approvata sul test.",
    }


def _issued_sri_weak_scan(row: dict) -> dict | None:
    """Require evidence of a recent SRI weak-echo scan at issuance.

    The primary track can be VMI; the independent SRI scan must have its
    own freshness and explicit available/failed state. A legacy null means
    unknown coverage, never proof that no weak echoes were observed.
    """
    ctx = row.get("issuance_context")
    if not isinstance(ctx, dict) or ctx.get("source") != "issuance_only":
        return None
    age = _num(ctx.get("weak_echo_age_minutes"))
    if (ctx.get("weak_echo_source_product") != "SRI"
        or ctx.get("weak_echo_scan_status") != "available"
        or age is None or not 0 <= age <= 35):
        return None
    return ctx


def _weak_distance(ctx: dict) -> float | None:
    distance = _num(ctx.get("weak_echo_nearest_km"))
    peak = _num(ctx.get("weak_echo_peak_mm_h"))
    if (distance is not None and 0 <= distance <= 105
        and peak is not None and peak >= 0.25):
        return distance
    return None


def _shadow_weak_echo(rows: list[dict], radius_km: int) -> dict:
    """Evaluate ONLY independently observed SRI issuance-time scans."""
    eligible: list[dict] = []
    for r in rows:
        ctx = _issued_sri_weak_scan(r)
        if ctx is None:
            continue
        distance = _weak_distance(ctx)
        shadow = dict(r)
        shadow["candidate_signal"] = bool(r["predicted_event"] or (
            distance is not None and distance <= radius_km
        ))
        eligible.append(shadow)

    positives = sum(bool(r["observed_event"]) for r in eligible)
    negatives = len(eligible) - positives
    status = "insufficient_issuance_features"
    holdout = _holdout(eligible)
    if positives >= MIN_EVENTS_FOR_SHADOW and negatives >= MIN_NON_EVENTS_FOR_SHADOW:
        late = (holdout.get("later_holdout") or {}).get("operational") or {}
        if late.get("event_samples", 0) >= MIN_TEST_EVENTS:
            status = "exploratory_comparison"
        else:
            status = "insufficient_holdout_events"
    return {
        "status": status,
        "radius_km": radius_km,
        "eligible_issued_snapshots": len(eligible),
        "event_samples": positives,
        "non_event_samples": negatives,
        "baseline_same_rows": _metrics(eligible, "predicted_event"),
        "candidate_same_rows": _metrics(eligible, "candidate_signal"),
        "chronological_split": {
            "cutoff_utc": holdout.get("cutoff_utc"),
            "earlier": ((holdout.get("earlier") or {}).get("operational")),
            "later_baseline": ((holdout.get("later_holdout") or {}).get("operational")),
        },
        "source": "issuance_context (registrato all'emissione, non all'esito)",
        "note": "Solo confronto esplorativo. Eco debole non significa pioggia al suolo o nucleo confermato.",
    }


# Fixed, predeclared strategies: no retrospective threshold optimization.
SHADOW_HORIZONS = (30, 60)
SHADOW_RADII_KM = (10, 15, 20, 30)
SHADOW_EMBARGO_MINUTES = 120
MIN_SHADOW_EVENTS = 30
MIN_SHADOW_NON_EVENTS = 100
MIN_SHADOW_HOLDOUT_EVENTS = 10
MIN_SHADOW_HOLDOUT_NON_EVENTS = 40
MIN_SHADOW_EVENT_DAYS = 3


def _chronological_shadow_split(rows: list[dict]) -> dict:
    times = sorted({_dt(r.get("issued_at")) for r in rows if _dt(r.get("issued_at"))})
    if len(times) < 10:
        return {
            "status": "insufficient_distinct_issuance_times",
            "cutoff_utc": None, "embargo_minutes": SHADOW_EMBARGO_MINUTES,
            "train": [], "test": [], "purged_rows": 0,
        }
    cutoff = times[min(len(times) - 1, max(1, int(len(times) * 0.7)))]
    embargo = timedelta(minutes=SHADOW_EMBARGO_MINUTES)
    # An issuance before the embargo is not enough: its outcome must also
    # have been available before the holdout begins (late verification).
    train = [r for r in rows if _dt(r["issued_at"]) < cutoff - embargo
             and _dt(r["verified_at"]) is not None
             and _dt(r["verified_at"]) < cutoff]
    test = [r for r in rows if _dt(r["issued_at"]) >= cutoff]
    return {
        "status": "chronological_split",
        "cutoff_utc": cutoff.isoformat(timespec="seconds"),
        "embargo_minutes": SHADOW_EMBARGO_MINUTES,
        "train": train, "test": test,
        "purged_rows": len(rows) - len(train) - len(test),
    }


def _shadow_cohort(rows: list[dict]) -> dict:
    reasons = Counter()
    cohort = []
    for row in rows:
        ctx = row.get("issuance_context")
        if not isinstance(ctx, dict) or ctx.get("source") != "issuance_only":
            reasons["legacy_without_issuance_context"] += 1
            continue
        if ctx.get("weak_echo_source_product") != "SRI":
            reasons["no_independent_sri_scan_metadata"] += 1
            continue
        if ctx.get("weak_echo_scan_status") != "available":
            reasons["sri_scan_unavailable_or_failed"] += 1
            continue
        age = _num(ctx.get("weak_echo_age_minutes"))
        if age is None or not 0 <= age <= 35:
            reasons["sri_scan_stale_or_undated"] += 1
            continue
        cohort.append(row)
    return {"rows": cohort, "excluded": dict(reasons.most_common())}


def _issued_strategy(row: dict, strategy: str) -> bool:
    """NO outcome, verification radar, or future observations read here."""
    baseline = row["predicted_event"]
    if strategy == "operational_baseline":
        return baseline
    if strategy == "watch_reference_not_an_alarm":
        return row["predicted_watch"]
    ctx = row["issuance_context"]
    distance = _weak_distance(ctx)
    if strategy == "baseline_plus_weak_15km_track_good":
        frames = _num(ctx.get("trajectory_frames"))
        return bool(baseline or (
            distance is not None and distance <= 15
            and ctx.get("trajectory_quality") == "good"
            and frames is not None and frames >= 3
        ))
    if strategy in {f"baseline_plus_weak_{r}km" for r in SHADOW_RADII_KM}:
        radius = int(strategy.rsplit("_", 1)[-1].removesuffix("km"))
        return bool(baseline or (distance is not None and distance <= radius))
    raise ValueError(f"Unknown shadow strategy: {strategy}")


def _shadow_eval(rows: list[dict], strategy: str) -> dict:
    adapted = [{**r, "shadow_signal": _issued_strategy(r, strategy)} for r in rows]
    return _metrics(adapted, "shadow_signal")


def _extra_shadow_cases(rows: list[dict], strategy: str) -> dict:
    extra = [
        r for r in rows
        if not r["predicted_event"] and _issued_strategy(r, strategy)
    ]
    tp = sum(r["observed_event"] for r in extra)
    fp = len(extra) - tp
    return {
        "additional_true_positives": tp,
        "additional_false_positives": fp,
        "additional_false_alarms_per_recovered_case":
            round(fp / tp, 2) if tp else None,
    }


def radar_shadow_experiment(rows: list[dict], horizons=SHADOW_HORIZONS) -> dict:
    """Paired shadow comparison for requested horizons, *not* threshold selection.

    Uses only recorded SRI scans available before issuance. A 70/30
    chronological holdout with a 120-minute embargo reduces temporal
    leakage. Overlapping storms still require external/episode validation.
    """
    rows = _verified_rows(rows)
    strategies = (
        "operational_baseline",
        "watch_reference_not_an_alarm",
        *(f"baseline_plus_weak_{r}km" for r in SHADOW_RADII_KM),
        "baseline_plus_weak_15km_track_good",
    )
    report = {
        "schema_version": "1.0",
        "status": "collecting",
        "mode": "read_only",
        "automatic_threshold_changes": False,
        "recommended_operational_strategy": None,
        "label": "local-event-v2: proxy radar/pioggia/fulmini, non pluviometro locale",
        "horizons": {},
        "policy": {
            "declared_strategies": list(strategies),
            "minimum_event_samples": MIN_SHADOW_EVENTS,
            "minimum_non_event_samples": MIN_SHADOW_NON_EVENTS,
            "minimum_holdout_events": MIN_SHADOW_HOLDOUT_EVENTS,
            "minimum_holdout_non_events": MIN_SHADOW_HOLDOUT_NON_EVENTS,
            "minimum_holdout_event_days": MIN_SHADOW_EVENT_DAYS,
            "chronological_fraction_train": 0.7,
            "holdout_embargo_minutes": SHADOW_EMBARGO_MINUTES,
            "training_outcomes_verified_before_cutoff": True,
            "watch_is_not_an_alarm": True,
            "thresholds_were_not_optimized_on_results": True,
        },
        "note": (
            "Le scansioni radar SRI devono essere registrate all'emissione. "
            "Il track VMI può essere principale, ma non sostituisce la copertura SRI. "
            "Righe sovrapposte ed eventi ripetuti non sono indipendenti; "
            "nessuna strategia viene applicata al nowcast operativo."
        ),
    }
    for horizon in horizons:
        all_rows = [r for r in rows if r["horizon_minutes"] == horizon]
        info = _shadow_cohort(all_rows)
        eligible = info["rows"]
        split = _chronological_shadow_split(eligible)
        train, test = split["train"], split["test"]
        all_events = sum(r["observed_event"] for r in eligible)
        all_non_events = len(eligible) - all_events
        test_events = sum(r["observed_event"] for r in test)
        test_non_events = len(test) - test_events
        test_event_days = len({
            (_dt(r["verified_at"]) or _dt(r["issued_at"])).date()
            for r in test if r["observed_event"]
        })
        readiness = (
            len(eligible) >= (MIN_SHADOW_EVENTS + MIN_SHADOW_NON_EVENTS)
            and all_events >= MIN_SHADOW_EVENTS
            and all_non_events >= MIN_SHADOW_NON_EVENTS
            and test_events >= MIN_SHADOW_HOLDOUT_EVENTS
            and test_non_events >= MIN_SHADOW_HOLDOUT_NON_EVENTS
            and test_event_days >= MIN_SHADOW_EVENT_DAYS
            and len(train) > 0
        )
        cohort_metrics = {
            strategy: {
                "whole_eligible_cohort": _shadow_eval(eligible, strategy),
                "earlier_train": _shadow_eval(train, strategy),
                "later_holdout": _shadow_eval(test, strategy),
                "holdout_extra_vs_baseline": _extra_shadow_cases(test, strategy),
            }
            for strategy in strategies
        }
        report["horizons"][str(horizon)] = {
            "status": "exploratory_sample_mature_not_validated" if readiness else "insufficient_issuance_data",
            "all_verified_rows": len(all_rows),
            "excluded": info["excluded"],
            "eligible_sri_scans": len(eligible),
            "eligible_positive_events": all_events,
            "eligible_negative_events": all_non_events,
            "eligible_with_weak_echo": sum(
                _weak_distance(r["issuance_context"]) is not None for r in eligible
            ),
            "eligible_verified_no_weak_echo": sum(
                _weak_distance(r["issuance_context"]) is None for r in eligible
            ),
            "chronological_split": {
                "status": split["status"],
                "cutoff_utc": split["cutoff_utc"],
                "embargo_minutes": split["embargo_minutes"],
                "train_rows": len(train), "holdout_rows": len(test),
                "purged_rows": split["purged_rows"],
                "holdout_event_samples": test_events,
                "holdout_non_event_samples": test_non_events,
                "holdout_distinct_positive_dates": test_event_days,
            },
            "strategies": cohort_metrics,
            "note": (
                "POD, FAR e CSI calcolati sul medesimo sottoinsieme SRI. "
                "Eventi verificati sovrapposti possono essere dipendenti. "
                "Anche un campione maturo è solo una valutazione esplorativa, "
                "non una probabilità calibrata né un trigger di allerta."
            ),
        }
    if all(r["status"] == "exploratory_sample_mature_not_validated"
           for r in report["horizons"].values()):
        report["status"] = "exploratory_samples_available"
    return report


def verification_replay(history: dict) -> dict:
    raw = history.get("rows") or []
    rows = _verified_rows(raw)
    result = {
        "status": "available" if rows else "unavailable",
        "history_rows": len(raw),
        "valid_unique_rows": len(rows),
        "period_start": rows[0].get("issued_at") if rows else None,
        "period_end": rows[-1].get("issued_at") if rows else None,
        "horizons": {},
        "note": (
            "Le verifiche riguardano il proxy local-event-v2: eco radar significativo "
            "entro 15 km, forte rain_1h o fulmini verificati. Non certificano "
            "pioggia o danni misurati sul punto di Giammoro."
        ),
    }
    for horizon in HORIZONS:
        subset = [r for r in rows if r["horizon_minutes"] == horizon]
        baseline = _metrics(subset, "predicted_event")
        watch = _metrics(subset, "predicted_watch")
        recovered = watch["true_positive"] - baseline["true_positive"]
        extra_false = watch["false_positive"] - baseline["false_positive"]
        misses = [r for r in subset if r["observed_event"] and not r["predicted_event"]]
        drivers = Counter(str(driver)[:80] for r in misses for driver in r.get("event_drivers", []) or [] if driver)
        coverage_rows = [
            r for r in subset if isinstance(r.get("verification_radar_fresh"), bool)
        ]
        result["horizons"][str(horizon)] = {
            "verification_radar_coverage": {
                "metadata_available_rows": len(coverage_rows),
                "radar_fresh": sum(r["verification_radar_fresh"] for r in coverage_rows),
                "radar_missing_or_stale": sum(not r["verification_radar_fresh"] for r in coverage_rows),
                "false_alarm_with_missing_radar": sum(
                    r["predicted_event"] and not r["observed_event"]
                    and not r["verification_radar_fresh"] for r in coverage_rows
                ),
                "note": "Freschezza alla VERIFICA: analisi della copertura, non variabile previsionale.",
            },
            "operational_baseline": baseline,
            "recorded_watch_not_an_alarm": watch,
            "additional_true_positives_if_watch_promoted": recovered,
            "additional_false_positives_if_watch_promoted": extra_false,
            "extra_false_positives_per_recovered_case": (
                round(extra_false / recovered, 2) if recovered > 0 else None
            ),
            "miss_event_drivers": dict(drivers.most_common(5)),
            "positive_clusters": _episodes(subset),
            "error_clusters": _error_episode_clusters(subset),
            "issuance_radar_by_episode": _cluster_issuance_radar(subset),
            "chronological_split": _holdout(subset),
            "weak_echo_shadow_15km": _shadow_weak_echo(subset, 15),
            "weak_echo_shadow_30km": _shadow_weak_echo(subset, 30),
            "structural_limit_120m": (
                "La regola corrente non usa la sola prossimità locale entro 15 km "
                "come evento previsto a 120 minuti; non va abbassata la soglia senza "
                "nuovi precursori all'emissione e verifica temporale."
                if horizon == 120 else None
            ),
        }
    return result


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlat = p2 - p1
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlon / 2) ** 2
    return 6371.0088 * 2 * math.asin(min(1, math.sqrt(a)))


def centroid_replay(archive: dict) -> dict:
    observations = archive.get("observations") or []
    groups: dict[tuple[str, str], dict[str, dict]] = defaultdict(dict)
    for row in observations:
        if not isinstance(row, dict):
            continue
        product = row.get("product")
        track = row.get("track_id")
        timestamp = row.get("timestamp")
        if product not in {"SRI", "VMI"} or not isinstance(track, str) or not track or _dt(timestamp) is None:
            continue
        lat, lon = _num(row.get("lat")), _num(row.get("lon"))
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        groups[(product, track)][str(timestamp)] = row

    segments: list[dict] = []
    lengths = []
    for (product, track), raw_rows in groups.items():
        ordered = sorted(raw_rows.values(), key=lambda r: _dt(r["timestamp"]))
        lengths.append(len(ordered))
        for prev, curr in zip(ordered, ordered[1:]):
            interval = (_dt(curr["timestamp"]) - _dt(prev["timestamp"])).total_seconds() / 60
            if interval < 2 or interval > 120:
                continue
            km = _haversine_km(
                float(prev["lat"]), float(prev["lon"]),
                float(curr["lat"]), float(curr["lon"]),
            )
            segments.append({
                "product": product,
                "track_id": track,
                "end_at": curr["timestamp"],
                "interval_minutes": round(interval, 1),
                "displacement_km": round(km, 1),
                "implied_speed_kmh": round(km * 60 / interval, 1),
                "recorded_tracking_quality": curr.get("tracking_quality"),
            })

    high_speed = [s for s in segments if s["implied_speed_kmh"] > 75]
    unflagged = [s for s in high_speed if s["recorded_tracking_quality"] == "good"]
    return {
        "status": "available" if groups else "unavailable",
        "source": "trajectory_observations.json",
        "products": {"SRI": sum(k[0] == "SRI" for k in groups), "VMI": sum(k[0] == "VMI" for k in groups)},
        "source_observations": len(observations),
        "unique_tracks": len(groups),
        "tracks_one_point": sum(n == 1 for n in lengths),
        "tracks_two_points": sum(n == 2 for n in lengths),
        "tracks_three_plus": sum(n >= 3 for n in lengths),
        "segments": len(segments),
        "segments_gt_15m": sum(s["interval_minutes"] > 15 for s in segments),
        "segments_gt_30m": sum(s["interval_minutes"] > 30 for s in segments),
        "segments_gt_75_kmh": len(high_speed),
        "segments_gt_90_kmh": sum(s["implied_speed_kmh"] > 90 for s in segments),
        "high_speed_unflagged_good": len(unflagged),
        "high_speed_examples": sorted(high_speed, key=lambda s: -s["implied_speed_kmh"])[:5],
        "note": (
            "Replay dei centroidi principali, NON dei raster originali né di tutte le "
            "celle secondarie. Velocità calcolate tra scansioni della stessa identità "
            "storica: scambi d'identità possono alterarle."
        ),
    }


def build(history: dict, trajectory: dict, cumulative: dict | None = None) -> dict:
    cumulative = cumulative or {}
    return {
        "schema_version": "1.0",
        "mode": "read_only",
        "automatic_threshold_changes": False,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "historical_verification": verification_replay(history),
        "radar_shadow_30_60": radar_shadow_experiment(history.get("rows") or []),
        "radar_shadow_120": radar_shadow_experiment(history.get("rows") or [], horizons=(120,)),
        "radar_centroid_continuity": centroid_replay(trajectory),
        "cumulative_reference": {
            "metric_version": (cumulative.get("summary") or {}).get("metric_version"),
            "horizons": (cumulative.get("summary") or {}).get("cumulative_by_horizon"),
            "note": "I cumulativi completi hanno un denominatore diverso dai 5.000 record rolling; non sommarli.",
        },
        "decision": "No automatic calibration: compare sensitivity, false alarms, causality and true issuance-time features first.",
        "limitations": [
            "Proxy radar locale: non è una validazione pluviometrica indipendente.",
            "Verifiche sovrapposte possono rappresentare lo stesso episodio.",
            "Il watch non è una previsione di impatto e non può diventare automaticamente un'allerta.",
            "Archivio centroidi incompleto: non ricostruisce i raster SRI e tutte le celle.",
            "I precursori storici mancanti non possono essere ricostruiti dagli esiti post-evento.",
        ],
    }


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--history", default="calibration_history.json")
    p.add_argument("--trajectory", default="trajectory_observations.json")
    p.add_argument("--verification", default="verification.json")
    p.add_argument("--output", default="_site/diagnostics/nowcast_replay.json")
    args = p.parse_args()
    def read(path):
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    result = build(read(args.history), read(args.trajectory), read(args.verification))
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Replay diagnostico:", result["historical_verification"]["valid_unique_rows"],
          "verifiche,", result["radar_centroid_continuity"]["segments"], "segmenti radar")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
