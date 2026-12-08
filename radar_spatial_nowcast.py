#!/usr/bin/env python3
"""Experimental SRI image-advection nowcast, based ONLY on acquired Radar-DPC frames.

Phase correlation estimates one dominant 2-D motion vector of the *whole*
precipitation field. This is a conservative spatial baseline, NOT dense optical
flow, cell growth modelling, operational alerts, or a calibrated forecast.
Missing or inconsistent observations yield NO forecast.
"""
from __future__ import annotations

import io
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from PIL import Image

MIN_ECHO_PIXELS = 80
MAX_SPEED_KMH = 100.0
MIN_HINDCAST_IOU = 0.30
MIN_PAIR_IOU = 0.30
HORIZONS = (15, 30, 60)
MAX_INTERVAL_SECONDS = 12 * 60
MIN_INTERVAL_SECONDS = 8 * 60


def timestamp(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (TypeError, ValueError):
        return None


def rgba(png):
    arr = np.asarray(Image.open(io.BytesIO(png)).convert("RGBA"), dtype=np.uint8)
    if arr.ndim != 3 or arr.shape[2] != 4:
        raise ValueError("Radar PNG not RGBA")
    return arr


def shift_no_wrap(arr, dy, dx):
    """Integer pixel translation with transparent/zero fill, never wraparound."""
    out = np.zeros_like(arr)
    h, w = arr.shape[:2]
    dy, dx = int(dy), int(dx)
    if abs(dy) >= h or abs(dx) >= w:
        return out
    y0, y1 = max(0, dy), min(h, h + dy)
    x0, x1 = max(0, dx), min(w, w + dx)
    out[y0:y1, x0:x1] = arr[y0-dy:y1-dy, x0-dx:x1-dx]
    return out


def rain_signal(img):
    # Avoid treating transparent radar gaps as clear weather.
    # Alpha is supplied by the official raster reproject/color mapping,
    # and marks pixels with an observed SRI >= 0.25 mm/h.
    mask = img[..., 3] >= 100
    return mask.astype(np.float32)


def overlap_score(a, b):
    a = a > 0.5
    b = b > 0.5
    union = np.count_nonzero(a | b)
    return float(np.count_nonzero(a & b) / union) if union else 0.0


def motion(a, b):
    """Global 2-D phase correlation of observed radar echo masks."""
    if a.shape != b.shape or a.ndim != 2:
        raise ValueError("Incompatible radar grids")
    if min(np.count_nonzero(a), np.count_nonzero(b)) < MIN_ECHO_PIXELS:
        raise ValueError("Insufficient precipitation pixels")
    h, w = a.shape
    # Hann window suppresses discontinuities from the geographic crop.
    window = np.hanning(h)[:, None] * np.hanning(w)[None, :]
    aa = (a - float(a.mean())) * window
    bb = (b - float(b.mean())) * window
    spectrum = np.fft.fft2(bb) * np.conj(np.fft.fft2(aa))
    norm = np.abs(spectrum)
    spectrum /= np.maximum(norm, 1e-8)
    corr = np.abs(np.fft.ifft2(spectrum))
    row, col = np.unravel_index(int(np.argmax(corr)), corr.shape)
    dy = int(row if row <= h//2 else row-h)
    dx = int(col if col <= w//2 else col-w)
    agreement = overlap_score(shift_no_wrap(a, dy, dx), b)
    return dy, dx, agreement


def metric_speed(dy, dx, minutes, bounds, height, width):
    south, west, north, east = [float(v) for v in bounds]
    lat_km = (north-south)*111.32/height
    lon_km = (east-west)*111.32*math.cos(math.radians((north+south)/2))/width
    km = math.hypot(dy*lat_km, dx*lon_km)
    return km*60.0/minutes


def forecast_layers(frame_rows, root: Path, bounds, generated_at):
    """Validate three consecutive REAL frames, hindcast, then write clearly labelled projections.

    frame_rows: manifest records ordered oldest to newest, with local Pages images.
    The method advects the observed latest raster without growing or weakening
    storms. Every output is labelled experimental and is never a radar observation.
    """
    base = {
        "status": "unavailable",
        "method": "global_phase_correlation_advection_v1",
        "role": "experimental_spatial_projection_not_radar_observation",
        "generated_at": generated_at,
        "forecast": [],
        "note": "Proiezione sperimentale disabilitata: non ci sono tre osservazioni consecutive coerenti.",
    }
    if len(frame_rows) < 3:
        return base
    last = frame_rows[-3:]
    times = [timestamp(x.get("time")) for x in last]
    if any(t is None for t in times) or not all(
        MIN_INTERVAL_SECONDS <= (times[i+1]-times[i]).total_seconds() <= MAX_INTERVAL_SECONDS
        for i in (0, 1)
    ):
        base["note"] = "Previsione spaziale non disponibile: intervalli radar irregolari."
        return base
    if timestamp(generated_at) is None or (
        timestamp(generated_at) - times[-1]).total_seconds() > 35*60:
        base["note"] = "Previsione spaziale non disponibile: radar non recente."
        return base
    try:
        images = [rgba((root/Path(row["file"]).name).read_bytes()) for row in last]
        if len({im.shape for im in images}) != 1:
            raise ValueError("Raster grids differ")
        signals = [rain_signal(im) for im in images]
        dy1, dx1, iou1 = motion(signals[0], signals[1])
        dy2, dx2, iou2 = motion(signals[1], signals[2])
        dt1 = (times[1]-times[0]).total_seconds()/60
        dt2 = (times[2]-times[1]).total_seconds()/60
        speed1=metric_speed(dy1,dx1,dt1,bounds,*signals[0].shape)
        speed2=metric_speed(dy2,dx2,dt2,bounds,*signals[1].shape)
        if max(speed1,speed2)>MAX_SPEED_KMH:
            raise ValueError("Unphysical displacement")
        # Require broadly coherent advection across both intervals.
        rate1=np.array([dy1/dt1,dx1/dt1])
        rate2=np.array([dy2/dt2,dx2/dt2])
        disagreement=math.hypot(*(rate2-rate1))*10.0
        if disagreement > 9.0:
            raise ValueError("Inconsistent successive radar flow")
        hindcast=shift_no_wrap(signals[1],round(dy1*dt2/dt1),
                              round(dx1*dt2/dt1))
        hindcast_iou=overlap_score(hindcast,signals[2])
        baseline_iou=overlap_score(signals[1],signals[2])
        if min(iou1,iou2,hindcast_iou)<MIN_HINDCAST_IOU or hindcast_iou<baseline_iou-0.05:
            raise ValueError("Hindcast not better than persistence")
        # A consensus of two observed vectors, weighted to latest interval.
        velocity=(rate1+2*rate2)/3
        if math.hypot(*velocity)<0.02:
            raise ValueError("No distinguishable image motion")
        for minutes in HORIZONS:
            dy,dx=[round(float(v)*minutes) for v in velocity]
            shifted=shift_no_wrap(images[-1],dy,dx)
            # Pale blue translucent projections, distinct from observed SRI
            # colors; alpha is transparent outside actual observed echoes.
            mask=shifted[...,3]>=100
            forecast=np.zeros_like(shifted)
            forecast[mask,:3]=[36,157,235]
            forecast[mask,3]=115
            name=f"projection-{minutes}-{int(times[-1].timestamp()*1000)}.png"
            buf=io.BytesIO()
            Image.fromarray(forecast,mode="RGBA").save(buf,format="PNG",optimize=True)
            (root/name).write_bytes(buf.getvalue())
            base["forecast"].append({
                "horizon_minutes": minutes,
                "time": (times[-1]+timedelta(minutes=minutes)).isoformat().replace("+00:00","Z"),
                "file": "radar_frames/"+name,
                "based_on": last[-1]["time"],
                "kind": "experimental_projection",
            })
        base.update({
            "status":"experimental",
            "method":"global_phase_correlation_advection_v1",
            "hindcast_iou":round(hindcast_iou,3),
            "persistence_iou":round(baseline_iou,3),
            "pair_iou":[round(iou1,3),round(iou2,3)],
            "speed_kmh":round(metric_speed(float(velocity[0])*60,float(velocity[1])*60,60,bounds,*signals[2].shape),1),
            "note":("Traslazione sperimentale dell'intero campo SRI osservato, "
                    "senza crescita/attenuazione. Non è una scansione radar né un'allerta; "
                    "la qualità fuori dal periodo di verifica non è calibrata."),
        })
    except (OSError, ValueError, TypeError, KeyError) as err:
        base["note"]="Proiezione non pubblicata: dati o movimento insufficienti ("+str(err)+")."
    return base
