"""Integrity checks shared by the DPC collector, tracking and radar map."""
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
import os

HOSTS = {"dpc-radar.s3.eu-south-1.amazonaws.com",
         "s3-prod-dpc-radar.s3.eu-south-1.amazonaws.com"}
LIMITS = {"SRI": 35, "VMI": 35, "SRT1": 90, "TEMP": 120,
          "CUM24": 180, "IR_108": 90, "LTG": 35}
MAX_BYTES = 48_000_000


class InvalidObservation(ValueError):
    """Only finite, public error codes may cross the publication boundary."""


def age_minutes(product, ms, now):
    age = (now.timestamp() * 1000 - ms) / 60000
    if not 0 <= age <= LIMITS[product]:
        raise InvalidObservation("timestamp_out_of_range")
    return int(age)


def checked_url(payload, product, ms, now=None):
    stamp = datetime.fromtimestamp(ms / 1000, timezone.utc)
    expected = {
        "TEMP": f"rete_terra/temp/{stamp:%Y%m%d%H%M}_1h_Temp.tif",
        "CUM24": f"rete_terra/MCM/cum24h/Merging_{stamp:%Y%m%d%H%M}_24h.tif",
    }.get(product, f"{product}/{stamp:%d-%m-%Y-%H-%M}.tif")
    url = payload.get("url")
    if payload.get("key") != expected or not isinstance(url, str) or ms % 60000:
        raise InvalidObservation("unexpected_product")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in HOSTS
            or parsed.port not in (None, 443) or parsed.username is not None
            or parsed.password is not None or unquote(parsed.path) != "/" + expected):
        raise InvalidObservation("unexpected_download")
    query = parse_qs(parsed.query, keep_blank_values=True)
    if "X-Amz-Date" in query or "X-Amz-Expires" in query:
        try:
            signed = datetime.strptime(query["X-Amz-Date"][0], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            ttl = int(query["X-Amz-Expires"][0])
        except (ValueError, KeyError):
            raise InvalidObservation("invalid_expiration") from None
        if not -60 <= ((now or datetime.now(timezone.utc)) - signed).total_seconds() < ttl:
            raise InvalidObservation("expired_download")
    return url


def error_code(exc):
    if isinstance(exc, InvalidObservation):
        return str(exc)
    status = getattr(getattr(exc, "response", None), "status_code", None)
    if isinstance(status, int):
        return f"http_{status}"
    name = type(exc).__name__
    if "Timeout" in name:
        return "timeout"
    if name == "SSLError":
        return "tls_error"
    if name == "ConnectionError":
        return "connection_error"
    return "unavailable"


def raster_path(product, ms):
    directory = os.getenv("METEO_CYCLE_DIR")
    if directory and product in ("SRI", "VMI"):
        return Path(directory) / f"{product}-{int(ms)}.tif"


def read_raster(product, ms):
    path = raster_path(product, ms)
    if path and path.is_file():
        return path.read_bytes()


def save_raster(product, ms, raw):
    path = raster_path(product, ms)
    if path:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".part")
            temp.write_bytes(raw)
            temp.replace(path)
        except OSError:
            pass  # Tracking can still request the exact same timestamp.


def source_health(data, previous):
    """Bounded per-source history. Count distinct collection cycles only."""
    now = data["meta"]["last_check_iso"]
    sources = {}
    for product, row in data["dpc_observations"]["products"].items():
        sources[product] = {"ok": bool(row.get("ok")), "at": row.get("timestamp"),
                            "attempts": row.get("attempts"), "error": row.get("error"),
                            "recovery_codes": row.get("recovery_codes", [])}
    li = data.get("mtg_li") or {}
    sources["MTG-LI"] = {"ok": li.get("status") == "ok", "at": li.get("observed_at"),
                         "status": li.get("status"), "selected_from": li.get("selected_from")}
    sources["local_rain"] = {"ok": data["local_precipitation"].get("observation_valid") is True}
    sources["tracking"] = {"ok": data["nowcast_tracking"].get("status") in ("detected", "no_cell")}
    old = (previous.get("source_health") or {}).get("cycles") or []
    cycles = [r for r in old if isinstance(r, dict) and r.get("at") != now][-95:]
    cycles.append({"at": now, "available": [k for k, row in sources.items() if row["ok"]]})
    for key, row in sources.items():
        row["available_cycles"] = sum(key in r.get("available", []) for r in cycles)
        row["consecutive_failures"] = 0
        for cycle in reversed(cycles):
            if key in cycle.get("available", []):
                break
            row["consecutive_failures"] += 1
    full = all(sources.get(k,{}).get("ok") for k in ("SRI","VMI","MTG-LI","local_rain","tracking"))
    full = full and bool((data.get("station_feed_health") or {}).get("online_support"))
    partial = any(sources.get(k,{}).get("ok") for k in ("MTG-LI","local_rain","tracking","SRT1"))
    mode = "completa" if full else "ridotta" if partial else "emergenza dati"
    return {"mode": mode, "updated_at": now, "sample_count": len(cycles), "sources": sources, "cycles": cycles}


if __name__ == "__main__":
    import json
    health = json.loads(Path("data.json").read_text())["source_health"]
    Path("_site/diagnostics/sources.json").write_text(json.dumps(health, indent=2))
