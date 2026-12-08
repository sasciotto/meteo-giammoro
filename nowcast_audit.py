#!/usr/bin/env python3
"""Read-only nowcast audit for independently verified archived event outcomes.

The cumulative metrics are canonical. The capped event archive is a *sample*
for cause exploration, not a way to recompute cumulative POD/FAR/CSI.
This script cannot change forecasts, alerts, station measurements or rules.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

HORIZONS = (30, 60, 120)
METRIC_VERSION = "local-event-v2"
OUTCOME_TYPES = {"miss", "false_alarm"}
MAX_EXAMPLES_PER_HORIZON = 5


def _safe_reason(value):
    # Only aggregate compact, human-readable reasons already in verification;
    # reject opaque, oversized or potentially executable payloads.
    if not isinstance(value, str):
        return None
    clean = " ".join(value.strip().split())[:100]
    return clean if clean else None


def audit(verification: dict, events: dict) -> dict:
    summary = verification.get("summary") or {}
    by_horizon = summary.get("cumulative_by_horizon") or {}
    archive = events.get("verification_event_archive") or []
    output = {
        "schema_version": "1.0",
        "metric_version": METRIC_VERSION,
        "source_updated_at": verification.get("updated_at"),
        "status": "available" if summary.get("metric_version") == METRIC_VERSION and by_horizon else "unavailable",
        "mode": "read_only_diagnostic",
        "automatic_threshold_changes": False,
        "horizons": {},
        "note": (
            "Le metriche cumulative per orizzonte sono ufficiali per il progetto; "
            "gli esempi e le cause provengono dall'archivio limitato degli eventi, "
            "quindi NON rappresentano la distribuzione completa né eventi indipendenti."
        ),
    }
    for horizon in HORIZONS:
        key = str(horizon)
        metrics = by_horizon.get(key) or {}
        rows = [
            r for r in archive
            if isinstance(r, dict)
            and r.get("horizon_minutes") == horizon
            and r.get("outcome") in OUTCOME_TYPES
            and isinstance(r.get("predicted_event"), bool)
            and isinstance(r.get("observed_event"), bool)
        ]
        reasons = {}
        examples = {}
        for kind, expected in (
            ("miss", (False, True)),
            ("false_alarm", (True, False)),
        ):
            relevant = [
                r for r in rows if (r["predicted_event"], r["observed_event"]) == expected
            ]
            counter = Counter()
            drivers = Counter()
            for row in relevant:
                for raw in row.get("prediction_reasons", []) or []:
                    reason = _safe_reason(raw)
                    if reason is not None:
                        counter[reason] += 1
                observation = row.get("observation") or {}
                for raw in observation.get("event_drivers", []) or []:
                    reason = _safe_reason(raw)
                    if reason is not None:
                        drivers[reason] += 1
            reasons[kind] = {
                "archive_cases": len(relevant),
                "prediction_reasons": [
                    {"reason": name, "count": n} for name, n in counter.most_common(5)
                ],
                "observation_drivers": [
                    {"driver": name, "count": n} for name, n in drivers.most_common(5)
                ],
            }
            examples[kind] = [
                {
                    "snapshot_id": str(r.get("snapshot_id", ""))[:40],
                    "verified_at": str(r.get("verified_at", ""))[:40],
                    "radar_fresh": (r.get("observation") or {}).get("radar_fresh"),
                    "radar_distance_km": (r.get("observation") or {}).get("radar_distance_km"),
                    "rain_1h_mm": (r.get("observation") or {}).get("rain_1h_mm"),
                } for r in relevant[:MAX_EXAMPLES_PER_HORIZON]
            ]
        output["horizons"][key] = {
            "cumulative": {
                k: metrics.get(k) for k in (
                    "samples", "event_samples", "true_positive", "false_positive",
                    "false_negative", "true_negative", "event_detection_percent",
                    "precision_percent", "false_alarm_ratio_percent", "csi_percent",
                )
            },
            "archive_reasons": reasons,
            "examples": examples,
        }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verification", default="verification.json")
    parser.add_argument("--events", default="events.json")
    parser.add_argument("--output", default="_site/diagnostics/nowcast.json")
    args = parser.parse_args()
    def read(path):
        try:
            return json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    result = audit(read(args.verification), read(args.events))
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Nowcast audit:", result["status"], "horizons:", ",".join(result["horizons"]))


if __name__ == "__main__":
    main()
