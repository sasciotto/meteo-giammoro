#!/usr/bin/env python3
"""Read-only public Pages probe. It never writes weather data or triggers updates."""
from __future__ import annotations

import argparse
import json
import re
import time
from datetime import datetime, timezone
from http.client import HTTPException
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.error import URLError

BASE = "https://sasciotto.github.io/meteo-giammoro/"
MAX_BYTES = 8 * 1024 * 1024
MAX_AGE_MINUTES = 45
FUTURE_TOLERANCE_MINUTES = 5


class NoRedirect(HTTPRedirectHandler):
    """Require the canonical HTTPS endpoint; never follow a downgrade."""

    def redirect_request(self, *args, **kwargs):
        return None


def fetch(path: str) -> bytes:
    url = BASE + path
    request = Request(url, headers={
        "User-Agent": "MeteoGiammoro-PublicMonitor/1.0",
        "Cache-Control": "no-cache",
        "Pragma": "no-cache",
    })
    # Default certificate and hostname validation; no TLS exceptions.
    with build_opener(NoRedirect()).open(request, timeout=15) as response:
        if response.status != 200:
            raise ValueError("unexpected_http_status")
        body = response.read(MAX_BYTES + 1)
        if not body or len(body) > MAX_BYTES:
            raise ValueError("invalid_payload_size")
        return body


def _object(raw: bytes) -> dict:
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("json_root_not_object")
    return value


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise ValueError("missing_timestamp")
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("timestamp_without_timezone")
    return dt.astimezone(timezone.utc)


def probe(fetcher=fetch, *, now=None) -> dict:
    """Check all public endpoints independently; no meteorological judgement."""
    now = now or datetime.now(timezone.utc)
    errors, warnings, endpoints = [], [], {}
    stamps = {}

    def read(path, checker):
        try:
            body = fetcher(path)
            checker(body)
            endpoints[path or "/"] = "ok"
        except (OSError, URLError, HTTPException, ValueError, UnicodeError, TypeError) as exc:
            # Keep diagnostics fixed and avoid logging arbitrary remote content.
            endpoints[path or "/"] = "failed"
            errors.append(f"{path or '/'}: {type(exc).__name__}")

    def check_home(body):
        html = body.decode("utf-8")
        if not re.search(r"<title>\s*Meteo Giammoro\s*</title>", html, re.I):
            raise ValueError("unexpected_home_title")
        if not re.search(r'<script\s+src=["\'](?:\./)?forecast_dashboard\.js["\']', html):
            raise ValueError("missing_dashboard_script")

    def check_js(body):
        # A CDN error page can return HTTP 200: require the actual JS entrypoint.
        if b"renderForecastDashboard" not in body or body.lstrip().startswith(b"<"):
            raise ValueError("unexpected_javascript")

    def check_stamp(name, value):
        stamp = _timestamp(value)
        stamps[name] = stamp
        age = (now - stamp).total_seconds() / 60
        if age > MAX_AGE_MINUTES:
            errors.append(f"{name}: stale ({age:.1f} min)")
        elif age < -FUTURE_TOLERANCE_MINUTES:
            errors.append(f"{name}: future timestamp ({age:.1f} min)")
        elif age > 30:
            warnings.append(f"{name}: freshness delayed ({age:.1f} min)")

    def check_manifest(body):
        value = _object(body)
        if value.get("schema_version") != "1.0" or value.get("meteo_schema") != "2.1":
            raise ValueError("unexpected_manifest_schema")
        check_stamp("status.json", value.get("meteo_stamp"))

    def check_data(body):
        value = _object(body)
        meta = value.get("meta")
        if not isinstance(meta, dict) or meta.get("schema_version") != "2.1":
            raise ValueError("unexpected_data_schema")
        if any(not isinstance(value.get(key), dict) for key in ("territory", "home_summary", "alert")):
            raise ValueError("missing_required_sections")
        state = meta.get("collector_status")
        if state not in ("ok", "degraded"):
            raise ValueError("unknown_collector_status")
        check_stamp("data.json", meta.get("last_check_iso"))
        if state == "degraded":
            warnings.append("collector degraded")
        alert = value["alert"]
        if alert.get("regional_status") == "unavailable":
            # This is a source-availability warning, NOT a weather warning.
            warnings.append("regional alert source unavailable")
        if alert.get("level_class") in ("unknown", None):
            warnings.append("official alert level not verified")

    read("", check_home)
    read("forecast_dashboard.js", check_js)
    read("status.json", check_manifest)
    read("data.json", check_data)
    if len(stamps) == 2 and stamps["status.json"] != stamps["data.json"]:
        errors.append("status/data timestamp mismatch")

    return {
        "checked_at": now.isoformat(timespec="seconds"),
        "status": "failed" if errors else "ok_with_warnings" if warnings else "ok",
        "endpoints": endpoints,
        "ages_minutes": {k: round((now - stamp).total_seconds() / 60, 1)
                         for k, stamp in stamps.items()},
        "errors": errors,
        "warnings": warnings,
        "meteorological_thresholds_changed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--retry-delay", type=int, default=20)
    args = parser.parse_args()
    report = probe()
    if report["status"] == "failed":
        print("First probe failed: retrying once after publication/CDN propagation interval.")
        print(json.dumps(report, ensure_ascii=False))
        time.sleep(max(0, min(30, args.retry_delay)))
        report = probe()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    for warning in report["warnings"]:
        print(f"::warning::{warning}")
    for error in report["errors"]:
        print(f"::error::{error}")
    return 1 if report["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
