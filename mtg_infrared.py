#!/usr/bin/env python3
"""Timestamp-verified EUMETView MTG FCI 10.5 um infrared observations.

WMS GetMap images are *rendered imagery*, NOT calibrated brightness
temperature. Never infer Kelvin, cloud top cooling or convective risk from RGB.
The collector fails closed and cannot prevent the radar site from publishing.
"""
from __future__ import annotations

import argparse
import io
import json
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from PIL import Image, ImageStat

WMS_URL = "https://view.eumetsat.int/geoserver/wms"
LAYER = "mtg_fd:ir105_hrfi"
SOURCE_PAGE = "https://view.eumetsat.int/productviewer/productDetails/mtg_fd%3Air105_hrfi"
BOUNDS = (37.72, 14.67, 38.69, 15.99)  # S, W, N, E; same as radar map.
SIZE = (640, 470)
MAX_SOURCE_AGE_MINUTES = 40
MAX_CAPABILITIES_BYTES = 24_000_000
MAX_IMAGE_BYTES = 4_000_000
LOGGER = logging.getLogger("mtg_infrared")


def parse_time(value: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError, TypeError):
        return None


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _local(tag: str) -> str:
    return str(tag).rsplit("}", 1)[-1]


def available_times(xml: bytes, now: datetime) -> list[datetime]:
    """Only trust the time dimension of the explicitly named WMS layer."""
    if len(xml) > MAX_CAPABILITIES_BYTES:
        raise ValueError("GetCapabilities XML too large")
    root = ET.fromstring(xml)
    exact = None
    for layer in root.iter():
        if _local(layer.tag) != "Layer":
            continue
        direct_name = next((child.text for child in layer
                            if _local(child.tag) == "Name"), None)
        if direct_name == LAYER:
            exact = layer
            break
    if exact is None:
        raise ValueError("Official MTG IR WMS layer unavailable")
    dimension = next((node for node in exact
                      if _local(node.tag) in {"Dimension", "Extent"} and
                      node.attrib.get("name", "").lower() == "time"
                      and (node.text or "").strip()), None)
    if dimension is None or not dimension.text:
        raise ValueError("IR layer has no explicit timestamp dimension")
    raw = dimension.text.strip()
    times = []
    # The WMS dimension can be discrete values or ISO start/end/period.
    # Do NOT infer an arbitrary TIME if the published time domain is unknown.
    for entry in raw.split(","):
        entry = entry.strip()
        parts = entry.split("/")
        if len(parts) == 1:
            at = parse_time(parts[0])
            if at is not None:
                times.append(at)
        elif len(parts) == 3:
            start, end = parse_time(parts[0]), parse_time(parts[1])
            period = re.fullmatch(r"PT(\d{1,2})M", parts[2], re.I)
            if start is None or end is None or not period:
                continue
            step = int(period.group(1))
            if step not in {5, 10, 15, 20, 30} or end < start:
                continue
            total = int((min(end, now) - start).total_seconds() // (step * 60))
            if total < 0:
                continue
            newest = start + timedelta(minutes=total * step)
            times.extend([newest - timedelta(minutes=i * step) for i in range(5)])
    recent = sorted(set(t for t in times if t <= now + timedelta(minutes=3)
                        and t >= now - timedelta(minutes=MAX_SOURCE_AGE_MINUTES)))
    return recent[-5:]


def _fetch_limited(session, params, limit, timeout=(5, 12)):
    with session.get(WMS_URL, params=params, timeout=timeout, stream=True) as response:
        response.raise_for_status()
        advertised = int(response.headers.get("content-length", "0") or "0")
        if advertised > limit:
            raise ValueError("EUMETView response exceeds byte limit")
        result = io.BytesIO()
        for block in response.iter_content(chunk_size=256 * 1024):
            result.write(block)
            if result.tell() > limit:
                raise ValueError("EUMETView response exceeds byte limit")
        return result.getvalue()


def download_image(session, when: datetime) -> bytes:
    south, west, north, east = BOUNDS
    raw = _fetch_limited(session, {
        "SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.1.1",
        "LAYERS": LAYER, "STYLES": "", "SRS": "EPSG:4326",
        "BBOX": f"{west},{south},{east},{north}",
        "WIDTH": SIZE[0], "HEIGHT": SIZE[1],
        "FORMAT": "image/png", "TRANSPARENT": "TRUE",
        "EXCEPTIONS": "application/vnd.ogc.se_xml",
        "TIME": iso(when),
    }, MAX_IMAGE_BYTES)
    if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("WMS returned no PNG image")
    with Image.open(io.BytesIO(raw)) as im:
        if im.size != SIZE:
            raise ValueError("Unexpected infrared image size")
        rgba = im.convert("RGBA")
        alpha_extrema = ImageStat.Stat(rgba.getchannel("A")).extrema[0]
        if alpha_extrema[1] == 0:
            raise ValueError("Infrared WMS image is fully transparent")
    return raw


def empty_manifest(now: datetime) -> dict:
    return {
        "schema_version": "1.0", "status": "unavailable",
        "source": "EUMETSAT EUMETView MTG FCI HRFI IR10.5 um WMS",
        "source_url": SOURCE_PAGE, "layer": LAYER,
        "generated_at": iso(now), "bounds": list(BOUNDS),
        "frames": [], "temperature_c": None, "cooling_rate_c_per_10min": None,
        "temperature_verified": False, "convection_detected": False,
        "note": "IR non acquisito o non recente. Immagini RGB non sono temperature fisiche; nessuna valutazione convettiva.",
    }


def build(output: Path, now: datetime | None = None, session=None) -> dict:
    """Best-effort independent observation; never publish fabricated frames."""
    output.mkdir(parents=True, exist_ok=True)
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)
    manifest = empty_manifest(now)
    session = session or requests.Session()
    try:
        caps = _fetch_limited(session, {
            "SERVICE": "WMS", "REQUEST": "GetCapabilities", "VERSION": "1.1.1",
        }, MAX_CAPABILITIES_BYTES, timeout=(5, 15))
        times = available_times(caps, now)
        if len(times) < 2:
            raise ValueError("Two recent verified infrared times not available")
        # Prefer two consecutive 10-minute observations. A WMS GetMap request
        # can fail independently without being mistaken for a clear sky.
        pairs = [(a, b) for a, b in zip(times, times[1:])
                 if 8 <= (b - a).total_seconds() / 60 <= 12]
        if not pairs:
            raise ValueError("No consecutive infrared snapshots")
        older, newer = pairs[-1]
        images = [download_image(session, t) for t in (older, newer)]
        for t, image in zip((older, newer), images):
            name = f"ir105-{int(t.timestamp() * 1000)}.png"
            (output / name).write_bytes(image)
            manifest["frames"].append({
                "time": iso(t), "file": "satellite_frames/" + name,
                "kind": "observed_wms_visualization",
                "timestamp_source": "EUMETView WMS layer time dimension",
            })
        manifest["status"] = "observed"
        manifest["note"] = (
            "Due immagini IR10.5 con timestamp dichiarato dal WMS e risposta PNG valida. "
            "Il WMS restituisce una visualizzazione, non temperatura radiometrica "
            "calibrata; nessun raffreddamento in °C o rischio temporalesco calcolato."
        )
    except (requests.RequestException, ValueError, ET.ParseError, OSError) as exc:
        LOGGER.warning("MTG IR observation unavailable: %s", exc)
        manifest["reason"] = str(exc)[:180]
    (output / "frames.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="_site/satellite_frames")
    opts = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    data = build(Path(opts.output))
    print("MTG IR10.5:", data["status"], "frames:", len(data["frames"]))


if __name__ == "__main__":
    main()
