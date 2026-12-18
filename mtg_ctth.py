#!/usr/bin/env python3
"""Calibrated MTG CTTH L2 pilot, independent of SRI and weather alerts.

EUMETSAT Data Store collection EO:EUM:DAT:0681 (10-min nominal cadence).
Never interpret WMS colours as temperature or treat missing data as clear skies.
This pilot checks live collection access and can validate two downloaded,
geolocated NetCDF observations. No unverified values are published.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np

COLLECTION_ID = "EO:EUM:DAT:0681"
CENTER = (38.2018, 15.31816)
LAT_BOUNDS = (37.72, 38.69)
LON_BOUNDS = (14.67, 15.99)
MAX_AGE_MINUTES = 45
MIN_INTERVAL_MINUTES = 8
MAX_INTERVAL_MINUTES = 12
MIN_VALID_PIXELS = 30
TEMPERATURE_NAMES = ("cloud_top_temperature", "cloud_top_temp", "ctth_temperature", "temperature")
LAT_NAMES = ("latitude", "lat")
LON_NAMES = ("longitude", "lon")


def stamp(value):
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (TypeError, ValueError):
        return None


def iso(value):
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def empty(now=None):
    now = stamp(now) or datetime.now(timezone.utc)
    return {
        "schema_version": "1.0", "status": "unavailable",
        "source": "EUMETSAT MTG FCI L2 Cloud Top Temperature and Height",
        "collection": COLLECTION_ID,
        "catalogue": "https://api.eumetsat.int/data/browse/collections/EO%3AEUM%3ADAT%3A0681?format=html",
        "generated_at": iso(now),
        "observations": [],
        "catalogue_recent_products": {"status": "not_checked", "latest_sensing_end": None,
                                      "age_minutes": None, "fresh_distinct_times": None},
        "temperature_c": None,
        "cooling_k_per_10min": None,
        "quality": "not_verified",
        "convection_detected": False,
        "note": "CTTH calibrato non disponibile: nessuna temperatura o tendenza dedotta da immagini RGB.",
    }


def _find_variable(root, aliases):
    """Require an explicitly named physical variable, not an arbitrary array."""
    found = []
    def visit(group):
        for name, variable in group.variables.items():
            if name.lower() in aliases:
                found.append(variable)
        for subgroup in group.groups.values():
            visit(subgroup)
    visit(root)
    if len(found) != 1:
        raise ValueError("Temperature or geolocation field missing or ambiguous")
    return found[0]


def read_geolocated_ctth(path: Path):
    """Accept ONLY decoded calibrated Kelvin with explicit lat/lon coordinates.

    This excludes native MTG geostationary-grid files without decoded geolocation:
    they need a separate documented projection transform, never guessed indices.
    """
    from netCDF4 import Dataset
    with Dataset(str(path), "r") as ds:
        temp = _find_variable(ds, TEMPERATURE_NAMES)
        lat = _find_variable(ds, LAT_NAMES)
        lon = _find_variable(ds, LON_NAMES)
        units = str(getattr(temp, "units", "")).strip().lower()
        if units not in {"k", "kelvin"}:
            raise ValueError("Calibrated cloud top temperature in Kelvin not verified")
        lat_units = str(getattr(lat, "units", "")).lower()
        lon_units = str(getattr(lon, "units", "")).lower()
        if "north" not in lat_units or "east" not in lon_units:
            raise ValueError("Latitude/longitude coordinates not verified")
        t = np.ma.asarray(temp[:]).astype(np.float64).filled(np.nan)
        y = np.ma.asarray(lat[:]).astype(np.float64).filled(np.nan)
        x = np.ma.asarray(lon[:]).astype(np.float64).filled(np.nan)
        if t.ndim != 2 or y.shape != t.shape or x.shape != t.shape:
            raise ValueError("Require one fully geolocated 2D cloud temperature grid")
        if t.size > 20_000_000:
            raise ValueError("Grid too large for observation pilot")
        if np.nanmax(np.abs(x)) > 180:
            x = np.where(x > 180, x - 360, x)
        selected = ((y >= LAT_BOUNDS[0]) & (y <= LAT_BOUNDS[1]) &
                    (x >= LON_BOUNDS[0]) & (x <= LON_BOUNDS[1]) &
                    np.isfinite(t) & (t >= 170) & (t <= 330))
        if np.count_nonzero(selected) < MIN_VALID_PIXELS:
            raise ValueError("Insufficient verified cloudy grid cells around Giammoro")
        return t, y, x, selected


def compare(first, second, first_time, second_time, now=None):
    """Spatially paired CTTH retrievals: descriptive cooling, NOT thunderstorm risk."""
    now = stamp(now) or datetime.now(timezone.utc)
    start, end = stamp(first_time), stamp(second_time)
    if start is None or end is None:
        raise ValueError("Timestamp must be UTC-aware")
    minutes = (end - start).total_seconds() / 60
    if not MIN_INTERVAL_MINUTES <= minutes <= MAX_INTERVAL_MINUTES:
        raise ValueError("CTTH observations not consecutive")
    if not -3 <= (now - end).total_seconds() / 60 <= MAX_AGE_MINUTES:
        raise ValueError("Latest CTTH observation stale or in the future")
    t0,lat0,lon0,valid0 = first
    t1,lat1,lon1,valid1 = second
    if t0.shape != t1.shape or not np.allclose(lat0,lat1,atol=0.005,equal_nan=True) or not np.allclose(lon0,lon1,atol=0.005,equal_nan=True):
        raise ValueError("CTTH geolocation changed: cannot compare unmatched pixels")
    common = valid0 & valid1 & np.isfinite(t0) & np.isfinite(t1)
    if np.count_nonzero(common) < MIN_VALID_PIXELS:
        raise ValueError("Insufficient pixels in consecutive cloud masks")
    delta = (t1[common] - t0[common]) * (10.0/minutes)
    # Reject gross jumps suggestive of remapping, fill values or artifacts.
    plausible = np.isfinite(delta) & (np.abs(delta) <= 35)
    if np.count_nonzero(plausible) < MIN_VALID_PIXELS:
        raise ValueError("CTTH retrieval evolution not physically credible")
    delta = delta[plausible]
    return {
        "timestamp_first": iso(start), "timestamp_latest": iso(end),
        "sample_count": int(delta.size),
        "median_cloud_top_c": round(float(np.median(t1[common]) - 273.15),1),
        "median_temperature_change_k_per_10min": round(float(np.median(delta)),2),
        "cooling_pixel_fraction_3k": round(float(np.mean(delta <= -3)),3),
        "method": "paired_geolocated_l2_ctth_pixels",
        "motion_compensated": False,
        "classification": "descriptive_only",
        "note": "Variazione termica a coordinate fisse, NON crescita di uno stesso nucleo. Lo spostamento delle nubi può alterare la misura.",
    }


def catalogue_freshness(collection, now):
    """Metadata only; never download or infer pixels from a catalogue entry."""
    products = collection.search(dtstart=now - timedelta(minutes=90), dtend=now)
    stamps = set()
    for product in products:
        dt = stamp(getattr(product, "sensing_end", None))
        if dt is not None and 0 <= (now - dt).total_seconds() <= 90 * 60:
            stamps.add(dt)
    latest = max(stamps, default=None)
    age = (now - latest).total_seconds() / 60 if latest else None
    return {
        "status": ("recent_metadata" if age is not None and age <= MAX_AGE_MINUTES
                   else "no_recent_dated_metadata"),
        "latest_sensing_end": iso(latest) if latest else None,
        "age_minutes": round(age, 1) if age is not None else None,
        "fresh_distinct_times": sum(
            (now - dt).total_seconds() <= MAX_AGE_MINUTES * 60 for dt in stamps),
    }


def build(out: Path, now=None, pair=None):
    """Data access readiness only, unless both explicit calibrated L2 files exist."""
    result = empty(now)
    now = stamp(now) or datetime.now(timezone.utc)
    if pair:
        try:
            path_a,path_b,time_a,time_b = pair
            metric=compare(read_geolocated_ctth(Path(path_a)),
                           read_geolocated_ctth(Path(path_b)),
                           time_a,time_b,now=now)
            result.update({
                "status": "descriptive", "quality": "calibrated_l2_geolocated",
                "observations": [metric["timestamp_first"],metric["timestamp_latest"]],
                "temperature_c": metric["median_cloud_top_c"],
                "cooling_k_per_10min": metric["median_temperature_change_k_per_10min"],
                "diagnostic": metric,
                "note": metric["note"],
            })
        except (OSError,ValueError,RuntimeError) as exc:
            result["note"] = "Dati L2 non verificabili: " + str(exc)[:160]
    else:
        if not (os.getenv("EUMETSAT_CONSUMER_KEY") and os.getenv("EUMETSAT_CONSUMER_SECRET")):
            result["status"] = "not_configured"
            result["note"] = "Dati numerici CTTH L2 richiedono credenziali EUMETSAT; nessuna temperatura derivata dalla grafica satellitare."
        else:
            try:
                import eumdac
                token=eumdac.AccessToken((os.environ["EUMETSAT_CONSUMER_KEY"],
                                          os.environ["EUMETSAT_CONSUMER_SECRET"]))
                collection=eumdac.DataStore(token).get_collection(COLLECTION_ID)
                result["status"]="collection_accessible"
                result["note"]="Collezione L2 CTTH accessibile: download, decodifica e geolocalizzazione calibrata ancora da convalidare. Nessuna temperatura pubblicata."
                try:
                    result["catalogue_recent_products"] = catalogue_freshness(collection, now)
                except Exception:
                    result["catalogue_recent_products"]["status"] = "search_unavailable"
            except Exception:
                result["status"]="unavailable"
                result["note"]="Collezione L2 CTTH non verificabile in questo ciclo: nessuna temperatura o tendenza disponibile."
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",default="_site/satellite_frames/ctth.json")
    parser.add_argument("--file-first",help="Earlier authenticated, geolocated L2 NetCDF")
    parser.add_argument("--file-latest",help="Later authenticated, geolocated L2 NetCDF")
    parser.add_argument("--time-first",help="UTC timestamp of first product")
    parser.add_argument("--time-latest",help="UTC timestamp of latest product")
    args=parser.parse_args()
    fields=(args.file_first,args.file_latest,args.time_first,args.time_latest)
    if any(fields) and not all(fields):
        parser.error("All four paired CTTH input fields are required")
    result=build(Path(args.output),pair=fields if all(fields) else None)
    print("MTG CTTH L2:",result["status"])


if __name__=="__main__":
    main()
