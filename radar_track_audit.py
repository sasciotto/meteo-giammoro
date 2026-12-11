#!/usr/bin/env python3
"""Read-only radar centroid continuity audit; never emits ETA or weather alerts."""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

CENTER = (38.2018, 15.31816)
MIN_GAP_MIN = 2
MAX_GAP_MIN = 45
MAX_SPEED_KMH = 100


def parsed_time(raw):
    try:
        dt = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError, TypeError):
        return None


def distance_km(a, b):
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat, dlon = lat2-lat1, lon2-lon1
    h = math.sin(dlat/2)**2 + math.cos(lat1)*math.cos(lat2)*math.sin(dlon/2)**2
    return 6371.0088 * 2 * math.asin(min(1, math.sqrt(h)))


def normalized(row):
    if not isinstance(row, dict) or row.get("product") not in ("SRI", "VMI"):
        return None
    try:
        lat, lon = float(row["lat"]), float(row["lon"])
    except (TypeError, ValueError, KeyError):
        return None
    stamp = parsed_time(row.get("timestamp"))
    if not stamp or not math.isfinite(lat) or not math.isfinite(lon):
        return None
    if not (35 <= lat <= 41 and 12 <= lon <= 19):
        return None
    track = row.get("track_id")
    if not isinstance(track, str) or not track.strip():
        return None
    return {**row, "lat": lat, "lon": lon, "_timestamp": stamp}


def evaluate(observations):
    """Report only independently time-ordered, explicitly matched good associations.

    Same track_id is necessary but never sufficient; no extrapolation or
    cross-product matching. This audit is diagnostic, not operational.
    """
    by_track = {}
    rejected = {}
    valid = []
    for raw in observations:
        row = normalized(raw)
        if row is None:
            rejected["invalid_observation"] = rejected.get("invalid_observation", 0) + 1
            continue
        valid.append(row)
        key = (row["product"], row["track_id"])
        by_track.setdefault(key, []).append(row)
    motions = []
    for (product, track), rows in sorted(by_track.items()):
        # Repeated commits for the same scan must not create artificial motion.
        rows = sorted(rows, key=lambda x: x["_timestamp"])
        unique = {}
        for row in rows:
            unique.setdefault(row["_timestamp"], row)
        previous = None
        for row in unique.values():
            if previous is None:
                previous = row
                continue
            minutes = (row["_timestamp"] - previous["_timestamp"]).total_seconds()/60
            reason = None
            if not MIN_GAP_MIN <= minutes <= MAX_GAP_MIN:
                reason = "invalid_interval"
            elif row.get("association") != "matched" or row.get("tracking_quality") != "good":
                reason = "unverified_association"
            elif previous.get("tracking_quality") != "good":
                reason = "unreliable_previous_detection"
            else:
                travel = distance_km((previous["lat"], previous["lon"]), (row["lat"], row["lon"]))
                speed = travel * 60 / minutes
                if speed > MAX_SPEED_KMH:
                    reason = "implausible_speed"
            if reason:
                rejected[reason] = rejected.get(reason, 0) + 1
            else:
                old_range = distance_km((previous["lat"], previous["lon"]), CENTER)
                new_range = distance_km((row["lat"], row["lon"]), CENTER)
                radial_change = round(new_range-old_range, 2)
                motions.append({
                    "product": product, "track_id": track,
                    "from": previous["timestamp"], "to": row["timestamp"],
                    "minutes": round(minutes, 2), "speed_kmh": round(speed, 1),
                    "distance_from_giammoro_km": round(new_range, 1),
                    "radial_change_km": radial_change,
                    "tendency": "approaching" if radial_change < -1 else
                                "receding" if radial_change > 1 else "indeterminate",
                    "classification": "historical_pair_not_a_forecast",
                })
            previous = row
    return {
        "schema_version": "1.0", "mode": "read_only",
        "status": "pairs_available" if motions else "insufficient_verified_pairs",
        "input_observations": len(observations),
        "scope": "historical_centroid_pairs_only",
        "independent_weather_events": None,
        "valid_observations": len(valid),
        "verified_pairs": len(motions),
        "rejected_pairs_by_reason": rejected,
        "motions": motions,
        "note": "Centroidi storici: avvicinamento radiale osservato, non previsione di impatto, ETA o allerta. La qualita good del primo punto non prova il movimento.",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", default="trajectory_observations.json")
    parser.add_argument("--output", default="radar_track_diagnostics.json")
    args = parser.parse_args()
    payload = json.loads(Path(args.archive).read_text(encoding="utf-8"))
    report = evaluate(payload.get("observations") or [])
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("Radar historical continuity:", report["status"], report["verified_pairs"], "verified pairs")


if __name__ == "__main__":
    main()
