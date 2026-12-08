#!/usr/bin/env python3
"""Independent, strictly time-matched SRI and MTG infrared observation diagnostic.

No vendor-specific claims. The optional MeteoRadar screenshot is an external
visual reference, not a quantitatively verifiable feed. Never derive rainfall
from cloudy RGB imagery, and never treat no-data as absence of precipitation.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

CENTER = [38.2018, 15.31816]
MONITOR_RADIUS_KM = 30
# File name kept for historical links; geographic scope is now the full circle.
MAX_RADAR_AGE_MINUTES = 40
MAX_IR_AGE_MINUTES = 40
MAX_ALIGNMENT_MINUTES = 5


def parse_time(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (ValueError, TypeError):
        return None


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def recent(timestamp, now, limit):
    dt = parse_time(timestamp)
    if dt is None:
        return False
    age = (now - dt).total_seconds() / 60
    return -3 <= age <= limit


def choose_latest(rows, now, minutes):
    return max((row for row in rows
                if isinstance(row, dict) and recent(row.get("time"), now, minutes)),
               key=lambda item: parse_time(item["time"]), default=None)


def classify_radar(frame):
    if not frame:
        return ("unavailable", "Nessun fotogramma radar SRI recente verificato.")
    strait = frame.get("area_30km") or {}
    if strait.get("coverage") != "verified":
        return ("coverage_unverified", "Copertura SRI nel raggio di 30 km da Giammoro non verificata.")
    if strait.get("rain_detected") is True and isinstance(strait.get("echo_pixels"), int) and strait["echo_pixels"] > 0:
        return ("radar_echo", "Precipitazione SRI rilevata entro 30 km da Giammoro; non implica un nucleo tracciato né un impatto locale.")
    if strait.get("rain_detected") is False and strait.get("echo_pixels") == 0:
        return ("no_radar_echo", "Nessuna precipitazione SRI >= 0,25 mm/h nel raggio verificato di 30 km, in questo fotogramma.")
    return ("coverage_unverified", "Risposta SRI incompleta: segnale non classificabile.")


def create(radar, infrared, now=None):
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    now = now.astimezone(timezone.utc)

    radar_rows = (radar or {}).get("frames") or []
    ir_rows = (infrared or {}).get("frames") or []
    radar_frame = choose_latest(radar_rows, now, MAX_RADAR_AGE_MINUTES)
    ir_frame = choose_latest(ir_rows, now, MAX_IR_AGE_MINUTES)
    radar_status, radar_note = classify_radar(radar_frame)

    # The producer's IR metadata must positively attest to its source.
    if infrared and (infrared.get("layer") != "mtg_fd:ir105_hrfi" or
                     infrared.get("status") != "observed"):
        ir_frame = None
    if ir_frame and ir_frame.get("kind") != "observed_wms_visualization":
        ir_frame = None
    if ir_frame and not (
        isinstance(ir_frame.get("file"), str)
        and ir_frame["file"].startswith("satellite_frames/ir105-")
    ):
        ir_frame = None

    radar_time = parse_time(radar_frame.get("time")) if radar_frame else None
    ir_time = parse_time(ir_frame.get("time")) if ir_frame else None
    skew = abs((radar_time - ir_time).total_seconds()) / 60 if radar_time and ir_time else None
    aligned = skew is not None and skew <= MAX_ALIGNMENT_MINUTES
    return {
        "schema_version": "1.0",
        "status": "synchronized" if aligned and radar_status not in {"unavailable", "coverage_unverified"} else "partial",
        "generated_at": iso(now),
        "region_name": "Giammoro e dintorni · raggio 30 km",
        "center": CENTER,
        "radius_km": MONITOR_RADIUS_KM,
        "radar": {
            "source": "Radar-DPC SRI",
            "time": iso(radar_time) if radar_time else None,
            "status": radar_status,
            "note": radar_note,
            "coverage_fraction": (radar_frame or {}).get("area_30km", {}).get("valid_fraction"),
            "echo_pixels": (radar_frame or {}).get("area_30km", {}).get("echo_pixels"),
            "max_sri_mm_h": (radar_frame or {}).get("area_30km", {}).get("max_sri_mm_h"),
        },
        "satellite": {
            "source": "EUMETSAT EUMETView MTG FCI IR10,5 WMS",
            "time": iso(ir_time) if ir_time else None,
            "status": "image_available" if ir_time else "unavailable",
            "note": ("Immagine IR visualizzata disponibile, non classificata automaticamente come nube convettiva."
                     if ir_time else "Nessuna immagine IR verificata nell'intervallo recente."),
        },
        "synchronization": {
            "aligned": aligned,
            "difference_minutes": round(skew, 1) if skew is not None else None,
            "threshold_minutes": MAX_ALIGNMENT_MINUTES,
            "note": ("Osservazioni temporalmente allineate; IR non è un sensore di pioggia."
                     if aligned else "Scansioni mancanti o separate di oltre 5 minuti: confronto diretto non ammesso."),
        },
        "external_meteoradar": {
            "status": "not_verified",
            "note": "La schermata MeteoRadar non fornisce qui un dato di precipitazione interrogabile con timestamp; non viene usata come verità radar.",
        },
        "impact_on_giammoro": "not_assessed",
        "trajectory": "not_inferred",
        "note": "La classificazione riguarda le precipitazioni nel raggio di 30 km da Giammoro, non nubi visibili né la formazione certa di temporali.",
    }


def build(radar_path: Path, ir_path: Path, output: Path, now=None):
    def read(path):
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    result = create(read(radar_path), read(ir_path), now=now)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--radar", default="_site/radar_frames/frames.json")
    parser.add_argument("--satellite", default="_site/satellite_frames/frames.json")
    parser.add_argument("--output", default="_site/comparison/strait.json")
    args = parser.parse_args()
    result = build(Path(args.radar), Path(args.satellite), Path(args.output))
    print("Giammoro 30 km: SRI =", result["radar"]["status"],
          "satellite =", result["satellite"]["status"],
          "aligned =", result["synchronization"]["aligned"])


if __name__ == "__main__":
    main()
