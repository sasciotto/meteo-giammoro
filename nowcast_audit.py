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
OUTCOME_TYPES = {"miss", "missed_event", "false_alarm"}
MAX_EXAMPLES_PER_HORIZON = 5


def _safe_reason(value):
    # Only aggregate compact, human-readable reasons already in verification;
    # reject opaque, oversized or potentially executable payloads.
    if not isinstance(value, str):
        return None
    clean = " ".join(value.strip().split())[:100]
    return clean if clean else None


def rolling_shadow(rows: list) -> dict:
    """Compare already stored 'watch' vs event alarms on the SAME rolling rows.

    This is not a forecast replay: predicted_watch was recorded at issuance and
    may describe monitoring, rather than a probability or proposed classifier.
    The limited rolling window cannot replace cumulative scores, especially
    when it has zero observed events.
    """
    result = {
        "status": "not_evaluable",
        "scope": "rolling_only",
        "method": "paired_existing_predicted_watch_vs_predicted_event",
        "note": (
            "Confronto esplorativo sulle sole verifiche rolling complete. "
            "La segnalazione watch non e' una previsione di impatto: "
            "nessun modello o soglia viene cambiato. "
            "Occorrono eventi positivi e negativi valutabili per ogni orizzonte."
        ),
        "horizons": {},
    }
    for horizon in HORIZONS:
        valid = [
            row for row in rows
            if isinstance(row, dict)
            and row.get("horizon_minutes") == horizon
            and row.get("outcome") != "inconclusive"
            and all(isinstance(row.get(k), bool)
                    for k in ("observed_event","predicted_event","predicted_watch"))
        ]
        counts = {}
        for label, field in (("current_event", "predicted_event"),
                             ("exploratory_watch", "predicted_watch")):
            tp=sum(1 for r in valid if r[field] and r["observed_event"])
            fp=sum(1 for r in valid if r[field] and not r["observed_event"])
            fn=sum(1 for r in valid if not r[field] and r["observed_event"])
            tn=sum(1 for r in valid if not r[field] and not r["observed_event"])
            counts[label]={"tp":tp,"fp":fp,"fn":fn,"tn":tn}
        observed_events=sum(1 for r in valid if r["observed_event"])
        observed_non_events=len(valid)-observed_events
        evaluable=observed_events>=10 and observed_non_events>=10
        result["horizons"][str(horizon)]={
            "evaluated_rows":len(valid),
            "observed_event_rows":observed_events,
            "observed_non_event_rows":observed_non_events,
            "comparison_ready":evaluable,
            "counts":counts,
            "warning": None if evaluable else
              "Campione rolling con eventi/non-eventi insufficienti: "
              "nessun miglioramento predittivo dimostrabile.",
        }
    if all(v["comparison_ready"] for v in result["horizons"].values()):
        result["status"]="descriptive_only"
    return result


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
        "shadow_baseline": rolling_shadow(verification.get("results") or []),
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
            missing_radar = sum(
                1 for row in relevant
                if (row.get("observation") or {}).get("radar_fresh") is False
            )
            causes = {
                "radar_non_recente_alla_verifica": missing_radar,
                "radar_recente_alla_verifica": sum(
                    1 for row in relevant
                    if (row.get("observation") or {}).get("radar_fresh") is True
                ),
                "radar_senza_metadato": len(relevant)-missing_radar-sum(
                    1 for row in relevant
                    if (row.get("observation") or {}).get("radar_fresh") is True
                ),
            }
            reasons[kind] = {
                "archive_cases": len(relevant),
                "observation_coverage": causes,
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
