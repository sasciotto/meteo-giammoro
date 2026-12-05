#!/usr/bin/env python3
"""Read-only public tools datasets: compact model series and optional marine forecast.

Marine model data are never treated as buoy observations or navigation guidance.
Errors never affect the weather collector nor the official alert pipeline.
"""
from __future__ import annotations

import argparse
import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

import home_forecast
import home_hourly_consensus

TZ = ZoneInfo("Europe/Rome")
MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
# Offshore model sampling point in the Gulf of Milazzo; API selects a sea cell.
MARINE_POINT = (38.24, 15.30)
MARINE_VARS = (
    "wave_height", "wave_direction", "wave_period", "sea_surface_temperature",
    "swell_wave_height", "swell_wave_direction", "swell_wave_period",
    "ocean_current_velocity", "ocean_current_direction",
)
MARINE_REUSE_MINUTES = 180
MARINE_STALE_MAX_MINUTES = 360
MODEL_IDS = home_hourly_consensus.MODEL_LABELS


def valid_number(value):
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        n = float(value)
        return round(n, 2) if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def parsed_time(value):
    if not value:
        return None
    try:
        value = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return value.replace(tzinfo=TZ) if value.tzinfo is None else value.astimezone(TZ)
    except (TypeError, ValueError):
        return None


def age_minutes(value, now):
    t = parsed_time(value)
    return (now - t).total_seconds() / 60 if t is not None else None


def wind_bearing(value):
    """Meteorological direction FROM; never turn a missing direction into north."""
    n = valid_number(value)
    return round(n % 360, 1) if n is not None and 0 <= n <= 360 else None


def wind_consensus_direction(rows: list[dict]) -> float | None:
    """Circular mean, withheld when model directions disagree or wind is calm."""
    directions = [
        wind_bearing(row.get("wind_direction"))
        for row in rows
        if valid_number(row.get("wind_kmh")) is not None
        and valid_number(row.get("wind_kmh")) >= 2
    ]
    directions = [angle for angle in directions if angle is not None]
    if len(directions) < 2:
        return None
    east = sum(math.sin(math.radians(angle)) for angle in directions)
    north = sum(math.cos(math.radians(angle)) for angle in directions)
    if math.hypot(east, north) / len(directions) < 0.65:
        return None
    return round((math.degrees(math.atan2(east, north)) + 360) % 360, 1)


def model_directions(raw: dict) -> dict[str, float | None]:
    hourly = raw.get("hourly") or {}
    times = hourly.get("time") or []
    angles = hourly.get("wind_direction_10m") or []
    if not isinstance(times, list) or not isinstance(angles, list):
        return {}
    result = {}
    for i, t in enumerate(times):
        local = parsed_time(t)
        if local is not None and i < len(angles):
            result[local.isoformat(timespec="minutes")] = wind_bearing(angles[i])
    return result


def meteogram(data: dict, model_cache: dict, now: datetime) -> dict:
    """Create a 72-hour, multi-model series from existing Open-Meteo cache."""
    models = {}
    raw_cache = {k: v for k, v in (model_cache or {}).items() if k in MODEL_IDS and isinstance(v, dict)}
    for model_id, raw in raw_cache.items():
        rows = home_forecast.hourly_forecast(raw, now, limit=72)
        selected = []
        directions = model_directions(raw)
        for row in rows:
            speed = valid_number(row.get("wind_kmh"))
            selected.append({
                "time": row.get("time"),
                **{name: valid_number(row.get(name)) for name in
                   ("temperature", "precipitation", "cloud_cover", "wind_kmh", "gust_kmh")},
                "wind_direction": directions.get(row.get("time")) if speed is not None and speed >= 2 else None,
            })
        if selected:
            models[MODEL_IDS[model_id]] = selected[:72]
    consensus, labels = home_hourly_consensus.consensus_hourly(raw_cache, now, limit=72)
    if not consensus:
        consensus = (data.get("home_summary") or {}).get("hourly") or []
    by_time = {}
    for model_rows in models.values():
        for model_row in model_rows:
            by_time.setdefault(model_row["time"], []).append(model_row)
    compact = []
    for row in consensus:
        if not isinstance(row, dict):
            continue
        matching = by_time.get(row.get("time"), [])
        valid_winds = [v for item in matching if (v := valid_number(item.get("wind_kmh"))) is not None]
        valid_gusts = [v for item in matching if (v := valid_number(item.get("gust_kmh"))) is not None]
        compact.append({
            "time": row.get("time"),
            "model_count": row.get("model_count"),
            **{name: valid_number(row.get(name)) for name in
               ("temperature", "precipitation", "precipitation_min", "precipitation_max",
                "cloud_cover", "wind_kmh", "gust_kmh")},
            "wind_direction": wind_consensus_direction(matching),
            "wind_min": min(valid_winds) if valid_winds else None,
            "wind_max": max(valid_winds) if valid_winds else None,
            "gust_min": min(valid_gusts) if valid_gusts else None,
            "gust_max": max(valid_gusts) if valid_gusts else None,
        })
    return {
        "source": "Consenso multi-modello orario, senza nuove richieste ai modelli",
        "generated_at": now.isoformat(timespec="seconds"),
        "available": bool(compact),
        "hours": compact[:72],
        "models": models,
        "model_labels": labels,
        "is_previous_forecast": bool((data.get("home_summary") or {}).get("stale")),
        "note": "Valori modellistici sul punto; incertezza fra modelli e non misura locale.",
    }


def _marine_rows(raw: dict, now: datetime) -> list[dict]:
    hourly = raw.get("hourly") or {}
    times = hourly.get("time")
    if not isinstance(times, list):
        return []
    output = []
    for i, t in enumerate(times):
        local = parsed_time(t)
        if local is None or local < now - timedelta(hours=1) or local > now + timedelta(hours=73):
            continue
        row = {"time": local.isoformat(timespec="minutes")}
        for name in MARINE_VARS:
            series = hourly.get(name)
            row[name] = valid_number(series[i]) if isinstance(series, list) and i < len(series) else None
        if any(row[name] is not None for name in MARINE_VARS):
            output.append(row)
    return output[:74]


def marine(previous: dict | None, now: datetime, fetch=None) -> dict:
    """Reuse recent marine forecast; preserve clearly marked stale data up to 6h."""
    previous = previous if isinstance(previous, dict) else {}
    age = age_minutes(previous.get("retrieved_at"), now)
    if previous.get("status") == "ok" and age is not None and 0 <= age < MARINE_REUSE_MINUTES:
        return previous
    result = {
        "status": "unavailable",
        "source": "Open-Meteo Marine API · modelli marini",
        "source_url": "https://open-meteo.com/en/docs/marine-weather-api",
        "retrieved_at": None,
        "requested_point": {"latitude": MARINE_POINT[0], "longitude": MARINE_POINT[1]},
        "model_grid_point": None,
        "hours": [],
        "note": "Previsione modellistica, non misurazione di boa. Non idonea da sola alla navigazione costiera.",
    }
    try:
        get = fetch or requests.get
        response = get(MARINE_URL, params={
            "latitude": MARINE_POINT[0], "longitude": MARINE_POINT[1],
            "hourly": ",".join(MARINE_VARS), "timezone": "Europe/Rome",
            "cell_selection": "sea", "forecast_days": 4,
        }, timeout=18)
        response.raise_for_status()
        raw = response.json()
        if not isinstance(raw, dict) or raw.get("error"):
            raise ValueError("Marine API returned error")
        rows = _marine_rows(raw, now)
        if not rows:
            raise ValueError("No current marine model values")
        result["status"] = "ok"
        result["retrieved_at"] = now.isoformat(timespec="seconds")
        result["model_grid_point"] = {
            "latitude": valid_number(raw.get("latitude")),
            "longitude": valid_number(raw.get("longitude")),
        }
        result["hours"] = rows
        return result
    except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
        # Keep previous values only when still within the strict stale window.
        if age is not None and 0 <= age <= MARINE_STALE_MAX_MINUTES and previous.get("hours"):
            result.update({
                "status": "stale", "retrieved_at": previous.get("retrieved_at"),
                "model_grid_point": previous.get("model_grid_point"),
                "hours": previous["hours"], "stale_age_minutes": int(age),
            })
        result["error_class"] = type(exc).__name__  # No credentials or raw URLs in JSON.
        return result


def apply(data: dict, previous: dict, model_cache: dict, now: datetime | None = None, fetch=None) -> dict:
    now = (now or datetime.now(TZ)).astimezone(TZ)
    data["tools_meteogram"] = meteogram(data, model_cache, now)
    data["tools_marine"] = marine((previous or {}).get("tools_marine"), now, fetch)
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data.json")
    parser.add_argument("--previous", default="/tmp/data-previous.json")
    parser.add_argument("--cache", default="/tmp/open-meteo-model-cache.json")
    args = parser.parse_args()
    path = Path(args.data)
    data = json.loads(path.read_text(encoding="utf-8"))
    previous = json.loads(Path(args.previous).read_text(encoding="utf-8")) if Path(args.previous).exists() else {}
    cache = json.loads(Path(args.cache).read_text(encoding="utf-8")) if Path(args.cache).exists() else {}
    apply(data, previous, cache)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Meteogramma:", len(data["tools_meteogram"]["hours"]), "ore; mare:", data["tools_marine"]["status"])


if __name__ == "__main__":
    main()
