#!/usr/bin/env python3
"""Read-only, non-critical AIS stability report for the existing GitHub workflow.

Computes diagnostic observations from *aggregate* AIS history and the current
collector status. Gaps between logged samples are NOT proof of a quiet sea,
missing vessels, or even a failed acquisition. No ship data is read or written.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ais_collector import parsed_time

WINDOW = timedelta(hours=24)
STALE = timedelta(minutes=35)
GAP = timedelta(minutes=35)
VALID_STATUSES = {"ok", "no_recent_positions", "unavailable"}


def summarize(data: dict, archive: dict, *, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone aware")
    now = now.astimezone(timezone.utc)
    data = data if isinstance(data, dict) else {}
    archive = archive if isinstance(archive, dict) else {}

    diag = data.get("tools_ais")
    diag = diag if isinstance(diag, dict) else {}
    at = parsed_time(diag.get("retrieved_at"))
    current_status = diag.get("status")
    if current_status not in VALID_STATUSES:
        current_status = "unknown"
    recent = at is not None and -timedelta(minutes=5) <= now - at <= STALE

    raw = archive.get("records")
    rows_by_time = {}
    if archive.get("schema_version") == "1.0" and isinstance(raw, list):
        for row in raw:
            if not isinstance(row, dict) or row.get("status") not in VALID_STATUSES:
                continue
            stamp = parsed_time(row.get("at"))
            if stamp is None or not now - WINDOW <= stamp <= now + timedelta(minutes=5):
                continue
            if row["status"] == "ok" and (
                type(row.get("count")) is not int or row["count"] <= 0
            ):
                continue
            rows_by_time[stamp] = row["status"]
    entries = sorted(rows_by_time.items())
    valid = sum(status == "ok" for _, status in entries)
    unavailable = sum(status == "unavailable" for _, status in entries)
    unverified = sum(status == "no_recent_positions" for _, status in entries)
    gaps = [
        int((stamp - previous).total_seconds() // 60)
        for (previous, _), (stamp, _) in zip(entries, entries[1:])
        if stamp - previous > GAP
    ]
    last_at = entries[-1][0] if entries else None
    last_status = entries[-1][1] if entries else None
    archived_recent = (
        last_at is not None and -timedelta(minutes=5) <= now - last_at <= STALE
    )
    status = (
        "healthy" if current_status == "ok" and recent and archived_recent and last_status == "ok"
        else "attention"
    )
    # This report intentionally has no per-vessel fields and no historical
    # zero-fill. Missing periods are diagnosed only between actual samples.
    return {
        "status": status,
        "evaluated_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "diagnostic_status": current_status,
        "diagnostic_recent": recent,
        "diagnostic_at": at.isoformat(timespec="seconds").replace("+00:00", "Z") if at else None,
        "archive_recent": archived_recent,
        "archive_last_status": last_status,
        "archive_at": last_at.isoformat(timespec="minutes").replace("+00:00", "Z") if last_at else None,
        "logged_attempts_24h": len(entries),
        "valid_samples_24h": valid,
        "source_unavailable_24h": unavailable,
        "coverage_unverified_24h": unverified,
        "observed_gaps_over_35_min_24h": len(gaps),
        "longest_observed_gap_min_24h": max(gaps, default=None),
        "interpretation": "Campioni AIS istantanei; lacune fra registrazioni, non numero di transiti o prova di copertura continua",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data.json")
    parser.add_argument("--history", default="ais_history.json")
    args = parser.parse_args()
    try:
        data = json.loads(Path(args.data).read_text(encoding="utf-8"))
        archive = json.loads(Path(args.history).read_text(encoding="utf-8"))
        report = summarize(data, archive)
    except (OSError, ValueError, TypeError) as exc:
        # Preserve the main weather workflow; report diagnostics in Actions.
        report = {"status": "unavailable", "error_class": type(exc).__name__}
    print("AIS stability monitor:", json.dumps(report, ensure_ascii=False))
    problems = []
    if report["status"] != "healthy":
        problems.append("snapshot AIS o storico non recente/verificabile")
    if report.get("source_unavailable_24h", 0):
        problems.append("acquisizioni AIS non disponibili")
    if report.get("observed_gaps_over_35_min_24h", 0):
        problems.append("intervalli >35 min fra campioni archiviati")
    if problems:
        print("::warning::Monitoraggio AIS: " + "; ".join(problems))
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as out:
            out.write("\n### Stabilità AIS · osservazioni non continue\n\n")
            out.write(f"- Stato diagnostica: **{report.get('status', 'unavailable')}**\n")
            out.write(f"- Tentativi archiviati nelle 24 ore: **{report.get('logged_attempts_24h', 'n/d')}**\n")
            out.write(f"- Campioni validi: **{report.get('valid_samples_24h', 'n/d')}**\n")
            out.write(f"- Intervalli >35 min tra campioni: **{report.get('observed_gaps_over_35_min_24h', 'n/d')}**\n")
            out.write("- Non rappresenta il numero di transiti, né una garanzia di copertura della rete AIS.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
