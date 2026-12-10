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


def _shadow_weak_echo(rows: list[dict], radius_km: int) -> dict:
    """Evaluate ONLY issuance-time SRI features, never verification-time radar."""
    eligible: list[dict] = []
    for r in rows:
        ctx = r.get("issuance_context")
        if (not isinstance(ctx, dict) or ctx.get("source") != "issuance_only"
            or ctx.get("radar_product") != "SRI"):
            continue
        if ctx.get("radar_fresh") is not True:
            continue
        distance = _num(ctx.get("weak_echo_nearest_km"))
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
