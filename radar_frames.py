#!/usr/bin/env python3
"""Build a small, genuinely georeferenced SRI Radar-DPC frame sequence for Pages.

Uses the post-January-2026 REST API (NOT the legacy WMS). Each published frame
comes from one successfully downloaded, timestamp-checked GeoTIFF. No frames
are synthesized/interpolated and network failures never imply zero rainfall.
Nothing is committed to the repository; published PNGs live in Pages artifacts.
"""
from __future__ import annotations

import argparse
import re
import io
import json
import logging
import math
import time
from datetime import datetime, timezone
from pathlib import Path
import observation_guard as guard

import numpy as np
from PIL import Image
from rasterio.io import MemoryFile
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject

import collector

# Geographic extent: Giammoro / Gulf of Milazzo, about 100 km each direction.
# Stored as [south, west, north, east] for the Leaflet ImageOverlay.
BOUNDS = (37.72, 14.67, 38.69, 15.99)
WIDTH, HEIGHT = 640, 470
FRAME_LIMIT = 7
STEP_MINUTES = 10
MAX_AGE_MINUTES = 35
MAX_RUNTIME_SECONDS = 115
SOURCE = "Dipartimento della Protezione Civile — Radar-DPC SRI"
SOURCE_URL = "https://radar.protezionecivile.it/#/pages/dashboard?zoom=6"
LICENSE_URL = "https://creativecommons.org/licenses/by-sa/4.0/deed.it"
# Lower bounds in mm/h; near-zero rain is transparent, not green.
COLORS = (
    (0.25, (42, 155, 102, 185)),
    (1.0, (78, 195, 86, 190)),
    (2.5, (206, 214, 57, 204)),
    (5.0, (250, 172, 37, 211)),
    (10.0, (230, 91, 48, 223)),
    (20.0, (163, 56, 122, 232)),
    (40.0, (112, 62, 158, 238)),
)
# Strait of Messina: a separate remote monitoring polygon, NOT Giammoro impact.
# Rectangle [south,west,north,east] includes the northern Strait / Messina.
STRAIT_BOUNDS = (38.05, 15.35, 38.35, 15.80)
CENTER_LAT, CENTER_LON = 38.2018, 15.31816
MONITOR_RADIUS_KM = 30.0


def area_30km_stats(values: np.ndarray, valid: np.ndarray) -> dict:
    """Actual 30 km geodesic-circle SRI coverage and echoes, independent of tracking."""
    south,west,north,east=BOUNDS
    lats=north-(np.arange(HEIGHT)+0.5)*(north-south)/HEIGHT
    lons=west+(np.arange(WIDTH)+0.5)*(east-west)/WIDTH
    dlat=np.radians(lats[:,None]-CENTER_LAT)
    dlon=np.radians(lons[None,:]-CENTER_LON)
    a=np.sin(dlat/2)**2+np.cos(np.radians(lats[:,None]))*math.cos(
        math.radians(CENTER_LAT))*np.sin(dlon/2)**2
    distance=6371.0*2*np.arcsin(np.sqrt(np.clip(a,0,1)))
    region=distance<=MONITOR_RADIUS_KM
    total=int(np.count_nonzero(region))
    observed=valid&region
    count=int(np.count_nonzero(observed))
    if not total or count/total<0.7:
        return {"coverage":"unverified","valid_fraction":round(count/max(total,1),3),
                "echo_pixels":None,"max_sri_mm_h":None,"rain_detected":None}
    vals=values[observed]
    echoes=vals>=0.25
    return {"coverage":"verified","valid_fraction":round(count/total,3),
            "echo_pixels":int(np.count_nonzero(echoes)),
            "max_sri_mm_h":round(float(np.max(vals)),2),
            "rain_detected":bool(np.any(echoes))}

LOG = logging.getLogger("radar_frames")


def strait_stats(values: np.ndarray, valid: np.ndarray) -> dict:
    """Summarise the original calibrated SRI grid, not the coloured PNG pixels."""
    south,west,north,east=BOUNDS
    s,w,n,e=STRAIT_BOUNDS
    rows=np.arange(HEIGHT)
    cols=np.arange(WIDTH)
    lat=north-(rows+0.5)*(north-south)/HEIGHT
    lon=west+(cols+0.5)*(east-west)/WIDTH
    region=(lat[:,None]>=s)&(lat[:,None]<=n)&(lon[None,:]>=w)&(lon[None,:]<=e)
    total=int(np.count_nonzero(region))
    observed=valid&region
    count=int(np.count_nonzero(observed))
    if total==0 or count/total<0.7:
        return {"coverage":"unverified","valid_fraction":round(count/max(total,1),3),
                "echo_pixels":None,"max_sri_mm_h":None,"rain_detected":None}
    values_in=values[observed]
    echo_count=int(np.count_nonzero(values_in>=0.25))
    return {"coverage":"verified","valid_fraction":round(count/total,3),
            "echo_pixels":echo_count,"max_sri_mm_h":round(float(np.max(values_in)),2),
            "rain_detected":bool(echo_count)}



def iso(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def utc_millis(now: datetime | None = None) -> int:
    return int((now or datetime.now(timezone.utc)).timestamp() * 1000)


def verify_api_response(payload: dict, requested_ms: int) -> str:
    """Require the advertised real TIFF key to describe the requested UTC frame."""
    return guard.checked_url(payload, "SRI", requested_ms)


def download_tiff(product_ms: int) -> bytes:
    return collector.dpc_download_product("SRI", product_ms)


def render_png(tiff: bytes) -> tuple[bytes, dict]:
    """Warp the actual raster to exactly one common EPSG:4326 image footprint."""
    south, west, north, east = BOUNDS
    with MemoryFile(tiff) as mem, mem.open() as dataset:
        if dataset.count < 1 or not dataset.crs:
            raise ValueError("GeoTIFF radar senza CRS o dati")
        dest = np.full((HEIGHT, WIDTH), np.nan, dtype=np.float32)
        reproject(
            source=dataset.read(1, masked=True),
            destination=dest,
            src_transform=dataset.transform,
            src_crs=dataset.crs,
            src_nodata=dataset.nodata,
            dst_transform=from_bounds(west, south, east, north, WIDTH, HEIGHT),
            dst_crs="EPSG:4326",
            dst_nodata=np.nan,
            resampling=Resampling.bilinear,
            init_dest_nodata=True,
        )
    valid = np.isfinite(dest) & (dest > -9000) & (dest < 1000)
    coverage = int(np.count_nonzero(valid))
    if coverage < WIDTH * HEIGHT * 0.02:
        raise ValueError("Raster senza copertura valida sufficiente nell'area")
    rgba = np.zeros((HEIGHT, WIDTH, 4), dtype=np.uint8)
    for i, (threshold, color) in enumerate(COLORS):
        upper = COLORS[i + 1][0] if i + 1 < len(COLORS) else math.inf
        mask = valid & (dest >= threshold) & (dest < upper)
        rgba[mask] = color
    colored = int(np.count_nonzero(rgba[..., 3]))
    buffer = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(buffer, format="PNG", optimize=True)
    try:
        import nowcast_v5
        cells = nowcast_v5.scene(dest, valid, BOUNDS, (CENTER_LAT, CENTER_LON))
    except Exception as exc:
        LOG.warning("V5: %s", type(exc).__name__)
        cells = None
    return buffer.getvalue(), {
        "_cells": cells,
        "coverage_fraction": round(coverage / (WIDTH * HEIGHT), 3),
        "echo_pixels": colored,
        "strait": strait_stats(dest,valid),
        "area_30km": area_30km_stats(dest,valid),
    }


def empty_manifest(now_ms: int) -> dict:
    return {
        "schema_version": "1.0",
        "status": "unavailable",
        "product": "SRI",
        "unit": "mm/h",
        "source": SOURCE,
        "source_url": SOURCE_URL,
        "license": "CC BY-SA 4.0",
        "license_url": LICENSE_URL,
        "generated_at": iso(now_ms),
        "bounds": list(BOUNDS),
        "strait_bounds": list(STRAIT_BOUNDS),
        "monitor_center": [CENTER_LAT, CENTER_LON],
        "monitor_radius_km": MONITOR_RADIUS_KM,
        "frames": [],
        "note": "Nessun fotogramma radar utilizzabile acquisito; dato non verificabile, non equivale ad assenza di pioggia.",
    }


def build(output: Path, now: datetime | None = None) -> dict:
    """Never fail the surrounding weather workflow; fail closed on missing source."""
    output.mkdir(parents=True, exist_ok=True)
    now_ms = utc_millis(now)
    manifest = empty_manifest(now_ms)
    scenes = []
    start = time.monotonic()
    try:
        try:
            last_ms = int(collector.dpc_last_product("SRI")["time"])
        except Exception:
            last_ms = 0
        if now is None and not 0 <= now_ms-last_ms <= MAX_AGE_MINUTES*60000:
            row = json.loads(Path("data.json").read_text())["dpc_observations"]["products"]["SRI"]
            last_ms = int(row["time_ms"]) if row.get("ok") else 0
        age = (now_ms - last_ms) / 60000
        if age < 0 or age > MAX_AGE_MINUTES:
            raise ValueError(f"Ultimo SRI non recente o nel futuro ({age:.1f} minuti)")
        for index in range(FRAME_LIMIT):
            if time.monotonic() - start > MAX_RUNTIME_SECONDS:
                LOG.warning("Limite tempo frame radar raggiunto, non scarico altri TIFF")
                break
            requested_ms = last_ms - index * STEP_MINUTES * 60_000
            try:
                try:
                    tiff = download_tiff(requested_ms)
                except Exception:
                    if now is not None or index >= 3 or time.monotonic()-start > 70:
                        raise
                    requested_ms -= 300000
                    tiff = download_tiff(requested_ms)
                png, stats = render_png(tiff)
                name = f"sri-{requested_ms}.png"
                (output / name).write_bytes(png)
                scenes.append((iso(requested_ms), stats.get("_cells")))
                manifest["frames"].append({
                    "time": iso(requested_ms),
                    "file": f"radar_frames/{name}",
                    "echo_pixels": stats["echo_pixels"],
                    "coverage_fraction": stats["coverage_fraction"],
                    "strait": stats.get("strait", {"coverage":"unverified","rain_detected":None}),
                    "area_30km": stats.get("area_30km", {"coverage":"unverified","rain_detected":None}),
                })
            except Exception as exc:
                LOG.warning("Frame SRI %s non acquisito: %s", iso(requested_ms), guard.error_code(exc))
        manifest["frames"].reverse()
        # Experimental spatial forecast from three real, time-regular frames.
        # Fail closed: never block publication of actual radar observations.
        import radar_spatial_nowcast
        # Prefer multi-system dense optical flow only if the hindcast has passed.
        # Fall back to the single-vector conservative model otherwise.
        try:
            import radar_multivector_nowcast
            multiple = radar_multivector_nowcast.derive(
                manifest["frames"], output, list(BOUNDS), manifest["generated_at"]
            )
        except Exception as exc:
            LOG.warning("Multi-vettore radar non disponibile: %s", exc)
            multiple = {"status": "unavailable", "note": "Optical flow non disponibile."}
        if multiple.get("status") == "experimental":
            manifest["spatial_nowcast"] = multiple
        else:
            manifest["spatial_nowcast"] = radar_spatial_nowcast.forecast_layers(
                manifest["frames"], output, list(BOUNDS), manifest["generated_at"]
            )
            manifest["spatial_nowcast"]["multi_vector_note"] = multiple.get("note")

        if manifest["frames"]:
            manifest["status"] = "ok" if len(manifest["frames"]) >= 2 else "single_frame"
            manifest["note"] = (
                f"{len(manifest['frames'])} fotogrammi SRI reali verificati; "
                "intervalli mancanti non interpolati e trasparenza non equivalente a pioggia assente."
            )
    except Exception as exc:
        LOG.warning("Sequenza Radar-DPC non disponibile: %s", guard.error_code(exc))
    if "spatial_nowcast" not in manifest:
        manifest["spatial_nowcast"] = {
            "status": "unavailable", "forecast": [],
            "note": "Radar non acquisito: nessuna proiezione spaziale creata.",
        }
    try:
        import nowcast_v5
        manifest["nowcast_v5"] = nowcast_v5.evolve(
            list(reversed(scenes)), now or datetime.now(timezone.utc))
    except Exception as exc:
        LOG.warning("V5: %s", type(exc).__name__)
        manifest["nowcast_v5"] = {"status": "unavailable", "mode": "shadow"}
    (output / "frames.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def reserve_time(payload, now):
    if payload.get("host") != "https://tilecache.rainviewer.com":
        return None
    return max((row["time"] for row in payload["radar"]["past"]
                if type(row.get("time")) is int and 0 <= now-row["time"] <= 2100
                and re.fullmatch(r"/v2/radar/[a-zA-Z0-9_-]{1,64}",row.get("path",""))),default=None)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", default="_site/radar_frames")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    summary = build(Path(args.output))
    if not summary["frames"]:
        try:
            response = collector.SESSION.get("https://api.rainviewer.com/public/weather-maps.json",timeout=(3,6))
            response.raise_for_status()
            payload = response.json()
            summary["reserve_time"] = reserve_time(payload, time.time())
            print("RainViewer metadata", summary["reserve_time"])
            if summary["reserve_time"]:
                summary["reserve_path"] = next(r["path"] for r in payload["radar"]["past"]
                    if r["time"] == summary["reserve_time"] and re.fullmatch(r"/v2/radar/[a-zA-Z0-9_-]{1,64}",r["path"]))
                path = Path(args.output)/"frames.json"
                temp = path.with_suffix(".tmp")
                temp.write_text(json.dumps(summary,ensure_ascii=False))
                temp.replace(path)
        except Exception as exc:
            LOG.warning("RainViewer: %s",type(exc).__name__)
    print("Radar-DPC SRI frames:", summary["status"], "count:", len(summary["frames"]))
    report = summary["nowcast_v5"]
    print("V5 shadow", report["status"], "scans", len(report.get("times", [])),
          "cells", len(report.get("cells", [])), "lost", len(report.get("lost", [])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
