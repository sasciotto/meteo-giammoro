#!/usr/bin/env python3
"""Read-only, non-redistributing AIS diagnostics for Giammoro / Gulf of Milazzo.

The site fetches allowed volunteer positions directly from Open Waters AIS in the
visitor's browser. Public data.json only stores aggregate counts, never positions.
This avoids republishing raw vessel coordinates in the public Git repository.
"""
from __future__ import annotations

import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

TZ = ZoneInfo("Europe/Rome")
URL = "https://ais.openwaters.io/v1/vessels"
BBOX = (38.07, 15.07, 38.52, 15.61)
MAX_AGE_MINUTES = 30
POSITION_TYPES = frozenset({
    "PositionReport", "StandardClassBPositionReport",
    "ExtendedClassBPositionReport", "LongRangeAisBroadcastMessage",
})
USER_AGENT = "MeteoGiammoro/1.0 (https://sasciotto.github.io/meteo-giammoro/)"


def numeric(value):
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def parsed_time(value):
    if not value:
        return None
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return t.astimezone(timezone.utc) if t.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


def volunteer_source(value):
    """Only volunteer receptions, not AISHub or aisstream upstream records."""
    return isinstance(value, str) and value.startswith(("station:", "udp:", "mmsi:"))


def valid_volunteer_feature(feature, now):
    """Check a recent actual position report, not a carried-forward static fix."""
    if not isinstance(feature, dict) or feature.get("type") != "Feature":
        return False
    props = feature.get("properties") or {}
    geo = feature.get("geometry") or {}
    if not isinstance(props, dict) or not volunteer_source(props.get("source")):
        return False
    if props.get("kind") != "vessel" or props.get("msg_type") not in POSITION_TYPES:
        return False
    mmsi = str(props.get("mmsi") or "")
    if not (len(mmsi) == 9 and mmsi.isdecimal() and mmsi[0] != "0"):
        return False
    if not isinstance(geo, dict) or geo.get("type") != "Point":
        return False
    coords = geo.get("coordinates")
    if not isinstance(coords, list) or len(coords) < 2:
        return False
    lon, lat = numeric(coords[0]), numeric(coords[1])
    if lat is None or lon is None or not (
        BBOX[0] <= lat <= BBOX[2] and BBOX[1] <= lon <= BBOX[3]
    ):
        return False
    stamp = parsed_time(props.get("seen"))
    if stamp is None:
        return False
    age = (now.astimezone(timezone.utc) - stamp).total_seconds() / 60
    return -5 <= age <= MAX_AGE_MINUTES


def collect(now=None, get=None):
    """Return only aggregates. Errors are best-effort and never fatal for meteo."""
    now = now or datetime.now(TZ)
    if now.tzinfo is None:
        raise ValueError("now must be timezone aware")
    result = {
        "schema_version": "1.1",
        "source": "Open Waters AIS — ricevitori volontari",
        "source_url": "https://openwaters.io/ais/",
        "license_url": "https://openwaters.io/ais/#license",
        "attribution": "Open Waters AIS e ricevitori volontari (condizioni ODbL/CC0)",
        "retrieved_at": now.isoformat(timespec="seconds"),
        "status": "unavailable", "coverage": "unverified",
        "bounds": [[BBOX[0], BBOX[1]], [BBOX[2], BBOX[3]]],
        "max_position_age_minutes": MAX_AGE_MINUTES,
        "recent_count": None,
        "excluded_other_sources": None,
        "note": "Conteggi diagnostici, non posizioni delle navi. Il browser legge direttamente la fonte. Non idoneo alla navigazione.",
    }
    try:
        request = get or requests.get
        response = request(
            URL,
            params={"bbox": ",".join(str(n) for n in BBOX), "max_age": "30m", "kind": "vessel"},
            headers={"User-Agent": USER_AGENT, "Accept": "application/geo+json, application/json"},
            timeout=12,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
            raise ValueError("Invalid GeoJSON")
        features = payload.get("features")
        if not isinstance(features, list):
            raise ValueError("Missing AIS features")
        allowed = {}
        for feat in features:
            if not valid_volunteer_feature(feat, now):
                continue
            props = feat["properties"]
            mmsi = str(props["mmsi"])
            stamp = parsed_time(props["seen"])
            if mmsi not in allowed or stamp > allowed[mmsi]:
                allowed[mmsi] = stamp
        result["recent_count"] = len(allowed)
        result["excluded_other_sources"] = sum(
            isinstance(f, dict) and not volunteer_source((f.get("properties") or {}).get("source"))
            for f in features
        )
        result["status"] = "ok" if allowed else "no_recent_positions"
        result["coverage"] = "observed" if allowed else "unverified"
    except (requests.RequestException, ValueError, TypeError, KeyError) as exc:
        result["error_class"] = type(exc).__name__
    return result


def apply(data, now=None, get=None):
    data["tools_ais"] = collect(now=now, get=get)
    return data


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data.json")
    args = parser.parse_args()
    path = Path(args.data)
    payload = json.loads(path.read_text(encoding="utf-8"))
    apply(payload)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("AIS diagnostic:", payload["tools_ais"]["status"],
          "posizioni volontarie recenti:", payload["tools_ais"]["recent_count"])


if __name__ == "__main__":
    main()
