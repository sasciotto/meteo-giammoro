#!/usr/bin/env python3
"""Append verified issued/observed pairs to the bounded, persistent replay history.

Never reconstruct issuance precursors from verification-time radar observations.
This artifact is diagnostic only and never modifies live decisions or alerts.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

MAX_ROWS = 5000
HORIZONS = {30, 60, 120}


def _stamp(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (TypeError, ValueError):
        return None


def _verified(row):
    if not isinstance(row, dict):
        return None
    h = row.get("horizon_minutes")
    if type(h) is not int or h not in HORIZONS:
        return None
    if row.get("outcome") == "inconclusive" or not all(
        type(row.get(k)) is bool for k in ("predicted_event", "predicted_watch", "observed_event")
    ):
        return None
    issued, checked = _stamp(row.get("issued_at")), _stamp(row.get("verified_at"))
    identity = row.get("snapshot_id")
    if not issued or not checked or checked <= issued or not isinstance(identity, str) or not identity:
        return None
    record = {
        "key": identity + ":" + str(h),
        "snapshot_id": identity,
        "issued_at": issued.isoformat(),
        "verified_at": checked.isoformat(),
        "horizon_minutes": h,
        "predicted_event": row["predicted_event"],
        "predicted_watch": row["predicted_watch"],
        "observed_event": row["observed_event"],
        "outcome": row.get("outcome"),
        "prediction_reasons": row.get("prediction_reasons") or [],
        "watch_reasons": row.get("watch_reasons") or [],
    }
    # Preserve only provenance explicitly recorded with the original snapshot.
    context = row.get("issuance_context")
    if isinstance(context, dict) and context.get("source") == "issuance_only":
        record["issuance_context"] = context
    observation = row.get("observation")
    if isinstance(observation, dict):
        record["event_drivers"] = observation.get("event_drivers") or []
        record["radar_distance_km"] = observation.get("radar_distance_km")
        record["rain_1h_mm"] = observation.get("rain_1h_mm")
        record["lightning_20km"] = observation.get("lightning_20km")
        record["verification_radar_fresh"] = (observation.get("coverage_shadow") or {}).get("radar_scan_fresh", observation.get("radar_fresh"))
    return record


def build(archive, verification, updated_at=None):
    rows = {}
    for previous in (archive.get("rows") or []):
        if not isinstance(previous, dict):
            continue
        key = previous.get("key")
        if not isinstance(key, str) or not key or not _stamp(previous.get("issued_at")):
            continue
        rows[key] = previous
    inserted = 0
    upgraded = 0
    for incoming in (verification.get("results") or []):
        record = _verified(incoming)
        if record is None:
            continue
        key = record["key"]
        old = rows.get(key)
        if old is None:
            rows[key] = record
            inserted += 1
        elif (record.get("issuance_context") and not old.get("issuance_context")):
            # Backfill issuance metadata only if recorded in the verified snapshot.
            rows[key] = {**old, "issuance_context": record["issuance_context"]}
            upgraded += 1
    ordered = sorted(
        rows.values(),
        key=lambda r: (_stamp(r["issued_at"]), r["key"]),
    )[-MAX_ROWS:]
    return {
        "schema_version": "1.0",
        "updated_at": updated_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "max_rows": MAX_ROWS,
        "rows": ordered,
    }, {"added": inserted, "issuance_context_backfilled": upgraded, "retained": len(ordered)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--verification", default="verification.json")
    parser.add_argument("--history", default="calibration_history.json")
    args = parser.parse_args()
    target = Path(args.history)
    original = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    verification = json.loads(Path(args.verification).read_text(encoding="utf-8"))
    report, stats = build(original, verification)
    if report["rows"] != original.get("rows"):
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Archivio replay:", stats)


if __name__ == "__main__":
    main()
