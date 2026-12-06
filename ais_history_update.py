#!/usr/bin/env python3
"""Archive AIS acquisition counts and timestamp-matched *forecast* context.

No vessel positions, identifiers, names, routes or per-source records are saved.
A valid positive count describes an instantaneous AIS snapshot, NOT transits.
Unavailable/no_recent_positions are missing observations, never zero vessels.
Weather fields are optional model forecasts from distinct geographic points,
recorded only at acquisition time (never retroactively assigned to old samples).
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ais_collector import parsed_time

SCHEMA_VERSION = "1.0"  # Additive optional "weather" fields: backward compatible.
RETENTION_DAYS = 31
MAX_RECORDS = 5000
VALID_STATUSES = frozenset({"ok", "no_recent_positions", "unavailable"})
WIND_MAX_AGE = 45
SEA_MAX_AGE = 180
MAX_FORECAST_HOUR_GAP = 60


def _count(value):
    """Integer count only, with bounded magnitude and no boolean coercion."""
    if type(value) is int and 0 < value <= 10000:
        return value
    return None


def _num(value, low, high):
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        n = float(value)
        return round(n, 2) if math.isfinite(n) and low <= n <= high else None
    except (TypeError, ValueError):
        return None


def _stamp(value):
    dt = parsed_time(value)
    return dt.isoformat(timespec="minutes").replace("+00:00", "Z") if dt else None


def _issue_time(value, sample, max_age):
    issue = parsed_time(value)
    if issue is None:
        return None
    age = (sample - issue).total_seconds() / 60
    return _stamp(value) if -5 <= age <= max_age else None


def _closest_hour(raw, sample):
    if not isinstance(raw, list):
        return None
    candidates = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        stamp = parsed_time(row.get("time"))
        if stamp is None:
            continue
        gap = abs((sample - stamp).total_seconds()) / 60
        if gap <= MAX_FORECAST_HOUR_GAP:
            candidates.append((gap, stamp, row))
    return min(candidates, key=lambda x: (x[0], x[1]))[2] if candidates else None


def _sanitize_weather(wx, sample):
    """Whitelist only model forecast values/provenance; reject backfills/stale issuances."""
    if not isinstance(wx, dict):
        return None
    clean = {}
    for family, max_age, limits in (
        ("wind", WIND_MAX_AGE, {
            "speed_kmh": (0, 250), "gust_kmh": (0, 300),
            "direction_deg": (0, 360), "models": (1, 10),
        }),
        ("sea", SEA_MAX_AGE, {
            "wave_height_m": (0, 30), "wave_period_s": (0, 60),
            "wave_direction_deg": (0, 360),
        }),
    ):
        src = wx.get(family)
        if not isinstance(src, dict):
            continue
        issue = _issue_time(src.get("issued_at"), sample, max_age)
        valid = parsed_time(src.get("valid_at"))
        if issue is None or valid is None or abs((sample - valid).total_seconds()) > MAX_FORECAST_HOUR_GAP * 60:
            continue
        cleaned = {k: _num(src.get(k), *bounds) for k, bounds in limits.items()}
        if family == "wind" and cleaned.get("models") is not None:
            cleaned["models"] = int(cleaned["models"])
        if not any(cleaned[k] is not None for k in (
            ("speed_kmh", "gust_kmh") if family == "wind" else ("wave_height_m", "wave_period_s")
        )):
            continue
        clean[family] = {
            "issued_at": issue, "valid_at": _stamp(src.get("valid_at")),
            **{k: v for k, v in cleaned.items() if v is not None},
        }
    return clean or None


def _model_weather(data, sample):
    if not isinstance(data, dict):
        return None
    result = {}
    wind = data.get("tools_meteogram") or {}
    if isinstance(wind, dict) and wind.get("available") and not wind.get("is_previous_forecast"):
        issue = _issue_time(wind.get("generated_at"), sample, WIND_MAX_AGE)
        row = _closest_hour(wind.get("hours"), sample)
        if issue is not None and row is not None:
            result["wind"] = {
                "issued_at": issue, "valid_at": row.get("time"),
                "speed_kmh": row.get("wind_kmh"),
                "gust_kmh": row.get("gust_kmh"),
                "direction_deg": row.get("wind_direction"),
                "models": row.get("model_count"),
            }
    sea = data.get("tools_marine") or {}
    if isinstance(sea, dict) and sea.get("status") == "ok":
        issue = _issue_time(sea.get("retrieved_at"), sample, SEA_MAX_AGE)
        row = _closest_hour(sea.get("hours"), sample)
        if issue is not None and row is not None:
            result["sea"] = {
                "issued_at": issue, "valid_at": row.get("time"),
                "wave_height_m": row.get("wave_height"),
                "wave_period_s": row.get("wave_period"),
                "wave_direction_deg": row.get("wave_direction"),
            }
    return _sanitize_weather(result, sample)


def _record(at, status, count, weather=None):
    timestamp = parsed_time(at)
    if timestamp is None or status not in VALID_STATUSES:
        return None
    valid = _count(count) if status == "ok" else None
    if status == "ok" and valid is None:
        return None
    result = {
        "at": timestamp.replace(second=0, microsecond=0).isoformat(timespec="minutes").replace("+00:00", "Z"),
        "status": status,
        "count": valid,
    }
    # Only a successfully observed AIS count can be paired with model context.
    if status == "ok":
        sanitized = _sanitize_weather(weather, timestamp)
        if sanitized is not None:
            result["weather"] = sanitized
    return result


def _prefer(first, second):
    """Prefer a valid count and preserve matched forecast context on retries."""
    score = {"ok": 2, "no_recent_positions": 1, "unavailable": 0}
    left, right = score[first["status"]], score[second["status"]]
    if left != right:
        return second if right > left else first
    if first.get("weather") and not second.get("weather"):
        return first
    return second


def update(previous: dict | None, ais: dict | None, now: datetime | None = None,
           data: dict | None = None) -> dict:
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
        row = _record(raw.get("at"), raw.get("status"), raw.get("count"), raw.get("weather"))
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
            weather = _model_weather(data, stamp) if status == "ok" else None
            row = _record(ais["retrieved_at"], status, ais.get("recent_count"), weather)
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
        "weather_definition": "Contesto modellistico del momento della raccolta: vento previsto Giammoro e onde previste Golfo di Milazzo, non misure in prossimità delle navi; nessun backfill",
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
        print("AIS history unreadable: archive left unchanged")
        return 0
    history = update(previous, data.get("tools_ais"), data=data)
    path.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("AIS history:", len(history["records"]), "aggregate samples; paired forecasts:",
          sum(bool(r.get("weather")) for r in history["records"]))


if __name__ == "__main__":
    main()
