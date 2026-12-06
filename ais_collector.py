#!/usr/bin/env python3
"""Best-effort OpenSeaFeed AIS snapshot for the Gulf of Milazzo.

Only real position reports are retained. Empty/failed feeds remain unavailable;
no historical positions are carried forward or presented as live. The data are
informational, not a navigation service.
"""
from __future__ import annotations

import json
import math
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from websocket import WebSocketTimeoutException, create_connection

SOURCE_URL = "https://openseafeed.com/"
STREAM_URL = "wss://stream.openseafeed.com/v1/stream"
TZ = ZoneInfo("Europe/Rome")
# Southern Tyrrhenian Sea / Gulf of Milazzo. Subscription corners are [lat, lon].
BOUNDING_BOX = ((38.07, 15.07), (38.52, 15.61))
MAX_AGE_MINUTES = 30
MAX_VESSELS = 150
MAX_FRAMES = 3500


def _number(value):
    if value is None or isinstance(value, bool) or value == "":
        return None
    try:
        n = float(value)
        return n if math.isfinite(n) else None
    except (ValueError, TypeError):
        return None


def _timestamp(value):
    if not value:
        return None
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return stamp.astimezone(timezone.utc) if stamp.tzinfo else None
    except (ValueError, TypeError, OverflowError):
        return None


def _ship_type(code):
    n = _number(code)
    if n is None:
        return "Tipo non disponibile"
    n = int(n)
    if 60 <= n < 70:
        return "Passeggeri / traghetto"
    if 70 <= n < 80:
        return "Mercantile"
    if 80 <= n < 90:
        return "Petroliera / cisterna"
    if n == 30:
        return "Pesca"
    if n == 36:
        return "Vela"
    if n == 37:
        return "Diporto"
    if n == 52:
        return "Rimorchiatore"
    return "Altro / non classificato"


def parse_position(payload, now):
    """Extract fresh valid positions; never infer coordinates from static reports."""
    if not isinstance(payload, dict) or payload.get("MessageType") not in {
        "PositionReport", "StandardClassBPositionReport", "ExtendedClassBPositionReport"
    }:
        return None
    metadata = payload.get("MetaData") or {}
    if not isinstance(metadata, dict):
        return None
    mmsi = str(metadata.get("MMSI") or "")
    if not (mmsi.isdecimal() and len(mmsi) == 9 and mmsi[0] != "0"):
        return None
    lat, lon = _number(metadata.get("latitude")), _number(metadata.get("longitude"))
    if lat is None or lon is None or not (
        BOUNDING_BOX[0][0] <= lat <= BOUNDING_BOX[1][0]
        and BOUNDING_BOX[0][1] <= lon <= BOUNDING_BOX[1][1]
    ):
        return None
    reported = _timestamp(metadata.get("time_utc"))
    if reported is None:
        return None
    age = (now.astimezone(timezone.utc) - reported).total_seconds() / 60
    if age < -5 or age > MAX_AGE_MINUTES:
        return None
    msg = payload.get("Message") or {}
    if not isinstance(msg, dict):
        msg = {}
    detail = next((msg.get(key) for key in (
        "PositionReport", "StandardClassBPositionReport", "ExtendedClassBPositionReport"
    ) if isinstance(msg.get(key), dict)), {})
    sog, cog = _number(detail.get("Sog")), _number(detail.get("Cog"))
    if sog is None or not 0 <= sog <= 102.2:
        sog = None
    if cog is None or not 0 <= cog < 360:
        cog = None
    ship_code = _number(metadata.get("ShipType"))
    code = int(ship_code) if ship_code is not None and 0 <= ship_code <= 99 else None
    name = str(metadata.get("ShipName") or "").strip()[:70]
    if not name or name.upper() in {"UNKNOWN", "N/A", "NONE", "UNDEFINED"}:
        name = None
    return {
        "mmsi": mmsi, "name": name, "ship_type": code,
        "type_label": _ship_type(code),
        "latitude": round(lat, 6), "longitude": round(lon, 6),
        "speed_kn": round(sog, 1) if sog is not None else None,
        "course_deg": round(cog, 1) if cog is not None else None,
        "position_time": reported.isoformat(timespec="seconds").replace("+00:00", "Z"),
    }


def collect(now=None, factory=None, seconds=10):
    """Collect a bounded snapshot; failures never block the meteorological pipeline."""
    now = now or datetime.now(TZ)
    if now.tzinfo is None:
        raise ValueError("now must be timezone aware")
    result = {
        "schema_version": "1.0", "source": "OpenSeaFeed",
        "source_url": SOURCE_URL,
        "license": "CC BY 4.0",
        "attribution": "Dati AIS: OpenSeaFeed e contributori, CC BY 4.0",
        "retrieved_at": now.isoformat(timespec="seconds"),
        "status": "unavailable",
        "coverage": "unverified",
        "bounds": [[*BOUNDING_BOX[0]], [*BOUNDING_BOX[1]]],
        "max_position_age_minutes": MAX_AGE_MINUTES,
        "vessels": [],
        "note": "AIS incompleto e potenzialmente ritardato; non usare per navigazione o sicurezza.",
    }
    socket = None
    ships = {}
    try:
        connect = factory or create_connection
        socket = connect(STREAM_URL, timeout=6)
        socket.settimeout(1.5)
        socket.send(json.dumps({
            "BoundingBoxes": [[list(BOUNDING_BOX[0]), list(BOUNDING_BOX[1])]],
            "InitialState": True,
        }))
        deadline = time.monotonic() + max(0, min(seconds, 25))
        frames = 0
        while time.monotonic() < deadline and frames < MAX_FRAMES:
            try:
                raw = socket.recv()
            except WebSocketTimeoutException:
                continue
            if not raw:
                break
            frames += 1
            try:
                payload = json.loads(raw)
            except (TypeError, ValueError):
                continue
            if isinstance(payload, dict) and (
                payload.get("MessageType") == "Error"
                or payload.get("type") == "error"
            ):
                raise ValueError("AIS stream returned an error")
            ship = parse_position(payload, now)
            if ship is None:
                continue
            previous = ships.get(ship["mmsi"])
            if previous is None or ship["position_time"] > previous["position_time"]:
                ships[ship["mmsi"]] = ship
        result["status"] = "ok" if ships else "no_recent_positions"
        result["vessels"] = sorted(
            ships.values(), key=lambda row: row["position_time"], reverse=True
        )[:MAX_VESSELS]
        result["received_frames"] = frames
    except Exception as exc:
        # Never publish partial data after transport or protocol failure.
        result["status"] = "unavailable"
        result["vessels"] = []
        result["error_class"] = type(exc).__name__
    finally:
        if socket is not None:
            try:
                socket.close()
            except Exception:
                pass
    return result


def apply(data, now=None, factory=None, seconds=10):
    data["tools_ais"] = collect(now=now, factory=factory, seconds=seconds)
    return data


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data.json")
    parser.add_argument("--seconds", type=float, default=10)
    args = parser.parse_args()
    p = Path(args.data)
    payload = json.loads(p.read_text(encoding="utf-8"))
    apply(payload, seconds=args.seconds)
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("AIS:", payload["tools_ais"]["status"],
          "imbarcazioni:", len(payload["tools_ais"]["vessels"]))
