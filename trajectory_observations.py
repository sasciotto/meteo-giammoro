#!/usr/bin/env python3
"""Archive observed radar centroids from real Meteo Giammoro snapshots.

Read-only Git backfill plus current data.json; never create or interpolate cells.
The archive is diagnostic, not a meteorological alert or a radar raster archive.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

MAX_RECORDS = 600
MAX_COMMITS = 1800
DAYS = 14
SHA = re.compile(r"^[0-9a-f]{40}$")


def utc(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            return None
        return dt.astimezone(timezone.utc)
    except (ValueError, TypeError):
        return None


def finite(value):
    try:
        n = float(value)
        return n if n == n and abs(n) != float("inf") else None
    except (TypeError, ValueError):
        return None


def observation(payload, source, now):
    """Only authentic radar detections with dated coordinates."""
    tr = payload.get("nowcast_tracking") or {}
    if tr.get("status") != "detected":
        return None
    product = tr.get("product")
    if product not in ("SRI", "VMI"):
        return None
    cell = tr.get("tracked_cell") or tr.get("cell") or {}
    lat, lon = finite(cell.get("lat")), finite(cell.get("lon"))
    timestamp = utc(tr.get("timestamp"))
    if (lat is None or lon is None or not 35 <= lat <= 41 or
            not 12 <= lon <= 19 or timestamp is None or
            timestamp > now + timedelta(minutes=5) or
            timestamp < now - timedelta(days=DAYS)):
        return None
    return {
        "timestamp": timestamp.isoformat(timespec="seconds"),
        "product": product,
        "track_id": str(tr.get("track_id") or ""),
        "lat": round(lat, 5), "lon": round(lon, 5),
        "peak_value": finite(cell.get("peak_value")),
        "unit": "mm/h" if product == "SRI" else "dBZ",
        "association": str((tr.get("association") or {}).get("status") or "unknown"),
        "tracking_quality": str((tr.get("track_quality") or {}).get("status") or "unknown"),
        "source_commit": source if SHA.fullmatch(source) else None,
    }


def git_commits(limit=MAX_COMMITS):
    try:
        result = subprocess.run(
            ["git", "log", "--since=14.days", f"-n{limit}", "--format=%H", "--", "data.json"],
            text=True, capture_output=True, check=True, timeout=30
        )
        return [s for s in result.stdout.splitlines() if SHA.fullmatch(s)]
    except (OSError, subprocess.SubprocessError):
        return []


def git_snapshot(sha):
    if not SHA.fullmatch(sha):
        return None
    try:
        result = subprocess.run(
            ["git", "show", f"{sha}:data.json"], capture_output=True, check=True,
            timeout=8, text=True
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return None


def build(current, existing, now=None, commits=None, loader=None):
    now = now or datetime.now(timezone.utc)
    records = {}
    def add(row):
        if not isinstance(row, dict):
            return
        timestamp = utc(row.get("timestamp"))
        if timestamp is None or not now-timedelta(days=DAYS) <= timestamp <= now+timedelta(minutes=5):
            return
        lat, lon = finite(row.get("lat")), finite(row.get("lon"))
        if lat is None or lon is None or not 35 <= lat <= 41 or not 12 <= lon <= 19:
            return
        if row.get("product") not in ("SRI", "VMI"):
            return
        # Repeated collector commits of the same acquisition count only once.
        key = (row["product"], timestamp.isoformat(), round(lat, 4), round(lon, 4))
        if key not in records:
            records[key] = row
    for row in (existing.get("observations") or []):
        add(row)
    for sha in (commits if commits is not None else git_commits()):
        data = (loader or git_snapshot)(sha)
        if isinstance(data, dict):
            add(observation(data, sha, now))
    add(observation(current, "", now))
    rows = sorted(records.values(), key=lambda x:x["timestamp"])[-MAX_RECORDS:]
    return {
        "schema_version": "1.0",
        "backfill_completed": True,
        "status": "available" if rows else "empty",
        "generated_at": now.isoformat(timespec="seconds"),
        "source": "Meteo Giammoro: osservazioni radar da data.json e cronologia Git",
        "reference": "Giammoro, Pace del Mela (ME)",
        "lookback_days": DAYS,
        "observations": rows,
        "note": ("Centroidi realmente registrati dal motore, NON immagini radar. "
                 "Un track_id non prova da solo la continuità del nucleo; "
                 "associazioni ambigue e non validate restano marcate."),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data.json")
    parser.add_argument("--archive", default="trajectory_observations.json")
    parser.add_argument("--no-git-backfill", action="store_true")
    args = parser.parse_args()
    source, target = Path(args.data), Path(args.archive)
    current = json.loads(source.read_text(encoding="utf-8"))
    try:
        existing = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    except (OSError, ValueError):
        existing = {}
    archive = build(current, existing, commits=([] if args.no_git_backfill or existing.get("backfill_completed") else None))
    target.write_text(json.dumps(archive, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print("Real radar observations archived:", len(archive["observations"]), archive["status"])


if __name__ == "__main__":
    main()
