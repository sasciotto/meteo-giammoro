#!/usr/bin/env python3
"""Persist only aggregate AIS acquisition counts and diagnostic availability.

No vessel positions, identifiers, names, routes or per-source records are saved.
A valid positive count describes an instantaneous AIS snapshot, NOT transits.
Unavailable/no_recent_positions are missing observations, never zero vessels.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ais_collector import parsed_time

SCHEMA_VERSION = "1.0"
RETENTION_DAYS = 31
MAX_RECORDS = 5000
VALID_STATUSES = frozenset({"ok", "no_recent_positions", "unavailable"})


def _count(value):
    """Integer count only, with bounded magnitude and no boolean coercion."""
    if type(value) is int and 0 < value <= 10000:
        return value
    return None


def _record(at, status, count):
    timestamp = parsed_time(at)
    if timestamp is None or status not in VALID_STATUSES:
        return None
    valid = _count(count) if status == "ok" else None
    # Malformed successful observations cannot be used to calculate statistics.
    if status == "ok" and valid is None:
        return None
    return {
        "at": timestamp.replace(second=0, microsecond=0).isoformat(timespec="minutes").replace("+00:00", "Z"),
        "status": status,
        "count": valid,
    }


def _prefer(first, second):
    """Do not overwrite a successful sample with an outage on the same minute."""
    score = {"ok": 2, "no_recent_positions": 1, "unavailable": 0}
    return second if score[second["status"]] >= score[first["status"]] else first


def update(previous: dict | None, ais: dict | None, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone aware")
    now = now.astimezone(timezone.utc)
    cutoff = now - timedelta(days=RETENTION_DAYS)
    rows = {}
    existing = (previous or {}).get("records") if isinstance(previous, dict) else None
    for raw in existing if isinstance(existing, list) else ():
        if not isinstance(raw, dict):
            continue
        row = _record(raw.get("at"), raw.get("status"), raw.get("count"))
        if row is None:
            continue
        stamp = parsed_time(row["at"])
        if cutoff <= stamp <= now + timedelta(minutes=5):
            key = row["at"]
            rows[key] = _prefer(rows[key], row) if key in rows else row

    ais = ais if isinstance(ais, dict) else {}
    stamp = parsed_time(ais.get("retrieved_at"))
    if ais.get("schema_version") == "1.1" and stamp is not None and (
        now - timedelta(minutes=30) <= stamp <= now + timedelta(minutes=5)
    ):
        status = ais.get("status")
        if status in VALID_STATUSES:
            row = _record(ais["retrieved_at"], status, ais.get("recent_count"))
            if row:
                key = row["at"]
                rows[key] = _prefer(rows[key], row) if key in rows else row

    ordered = [rows[key] for key in sorted(rows)][-MAX_RECORDS:]
    return {
        "schema_version": SCHEMA_VERSION,
        "source": "Open Waters AIS — ricevitori volontari",
        "source_url": "https://openwaters.io/ais/",
        "updated_at": now.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "retention_days": RETENTION_DAYS,
        "nominal_interval_minutes": 15,
        "metric": "MMSI distinti con posizione AIS recente per singolo snapshot; NON conteggio transiti",
        "availability_definition": "ok = campione valido; no_recent_positions = copertura non verificata; unavailable = errore acquisizione",
        "records": ordered,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data.json")
    parser.add_argument("--history", default="ais_history.json")
    args = parser.parse_args()
    data = json.loads(Path(args.data).read_text(encoding="utf-8"))
    path = Path(args.history)
    try:
        previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, ValueError):
        # Corrupt history should not falsely erase the weather pipeline.
        # Save nothing rather than silently overwrite the previous archive.
        print("AIS history unreadable: archive left unchanged")
        return 0
    history = update(previous, data.get("tools_ais"))
    path.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("AIS history:", len(history["records"]), "aggregate samples; valid:",
          sum(r["status"] == "ok" for r in history["records"]))


if __name__ == "__main__":
    main()
