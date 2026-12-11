#!/usr/bin/env python3
"""Read-only semantic audit for cloud-cover estimates and radar-cell nowcast.

Produces a diagnostic manifest; never modifies forecasts, thresholds or alerts.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


def _num(value):
    try:
        if value is None or value == "":
            return None
        number = float(value)
        return number if number == number and abs(number) != float("inf") else None
    except (TypeError, ValueError):
        return None


def audit(data: dict) -> dict:
    checks = []

    def add(key: str, status: str, message: str) -> None:
        checks.append({"id": key, "status": status, "message": message})

    home = data.get("home_summary", {}) or {}
    current = home.get("current", {}) or {}
    sky = current.get("sky_estimate", {}) or {}
    sky_status = sky.get("status")
    if sky_status == "model_consensus":
        count = _num(sky.get("model_count"))
        cloud = _num(sky.get("cloud_cover"))
        spread = _num(sky.get("spread"))
        if count is None or count < 2 or cloud is None or not 0 <= cloud <= 100:
            add("sky_source", "error", "Consenso dichiarato con dati modello insufficienti o invalidi.")
        elif spread is not None and spread >= 35 and not sky.get("disagreement"):
            add("sky_source", "error", "Modelli discordanti, ma la variabilità non è dichiarata.")
        else:
            add("sky_source", "warning" if sky.get("disagreement") else "ok",
                f"Copertura prevista {cloud:.0f}%, {int(count)} modelli, spread {spread} punti; non misura diretta.")
    elif sky_status in {"single_model", "unavailable"}:
        add("sky_source", "warning", "Cielo non validato da più modelli: nessuna osservazione diretta.")
    else:
        add("sky_source", "warning", "Metadati della nuvolosità corrente assenti o legacy.")

    tracking = data.get("nowcast_tracking", {}) or {}
    approaching = data.get("approaching_cells", {}) or {}
    motion = tracking.get("motion", {}) or {}
    quality = tracking.get("track_quality", {}) or {}
    frames = _num(motion.get("frames"))
    count = _num(approaching.get("count")) or 0
    if tracking.get("status") == "detected":
        if count > 0 and (frames is not None and frames < 3) and any(
            cell.get("trajectory_source") == "main_track_multi_frame"
            for cell in approaching.get("cells", []) or []
            if isinstance(cell, dict)
        ):
            add("radar_trajectory", "error", "Traiettoria principale confermata con meno di tre scansioni.")
        elif count > 0 and quality.get("status") == "suspect":
            add("radar_trajectory", "error", "Associazione sospetta esposta come traiettoria confermata.")
        elif motion.get("approaching") and (frames is None or frames < 3 or quality.get("status") != "good"):
            add("radar_trajectory", "warning", "Movimento possibile ma traiettoria non ancora confermata.")
        else:
            add("radar_trajectory", "ok", "Rilevamento radar e stato del tracking mantenuti distinti.")
    else:
        add("radar_trajectory", "ok", "Nessuna traiettoria da confermare in questo ciclo.")

    nowcast = home.get("nowcast_simple", {}) or {}
    radar_age = _num(tracking.get("age_minutes"))
    if nowcast.get("status") == "incoming" and (
        radar_age is None or radar_age > 40 or tracking.get("status") not in {"detected", "no_cell"}
    ):
        add("nowcast_freshness", "error", "Arrivo annunciato senza radar corrente.")
    else:
        add("nowcast_freshness", "ok", "Nessun arrivo annunciato da scansioni scadute.")

    weak_echoes = [
        _num(echo.get("distance_km"))
        for echo in tracking.get("sri_weak_echoes", []) or []
        if isinstance(echo, dict) and (_num(echo.get("peak_value")) or 0) >= 0.25
    ]
    nearest_weak = min((value for value in weak_echoes if value is not None), default=None)
    if nearest_weak is not None and nearest_weak <= 15 and (
        tracking.get("status") in {"detected", "no_cell"} and
        radar_age is not None and 0 <= radar_age <= 40
    ):
        labels = " ".join(
            str(value or "") for value in (
                nowcast.get("detail"),
                (nowcast.get("indicators") or {}).get("eco_debole"),
                nowcast.get("text"),
            )
        ).lower()
        # Generic references to radar echoes do not disclose the weak echo.
        disclosed = (
            "eco" in labels and "debol" in labels
            and any(marker in labels for marker in (
                f"{nearest_weak:.0f} km", f"{nearest_weak:.1f} km",
            ))
        )
        add("weak_echo", "ok" if disclosed else "warning",
            f"Eco SRI debole a {nearest_weak:.1f} km: "
            + ("dichiarato come non tracciabile" if disclosed else "non visibile nella sintesi"))
    else:
        add("weak_echo", "ok", "Nessun eco debole recente vicino che richieda una nota.")

    local = data.get("local_precipitation", {}) or {}
    if local.get("point_measurement_available") is True and local.get("area_values_are_not_point_measurements"):
        add("radar_vs_gauge", "error", "Pixel radar erroneamente identificato come misura puntuale.")
    else:
        add("radar_vs_gauge", "ok", "Pixel radar e misura pluviometrica mantenuti distinti.")

    # Radar areal maxima are not the intensity measured at Giammoro.
    local_radar = (((local.get("radar") or {}).get("sri") or {}).get("5") or {})
    area_max = _num(local_radar.get("max"))
    point = _num(local_radar.get("point"))
    if area_max is not None and point is not None and area_max > point + 2:
        add("point_vs_area", "warning",
            f"Pixel Giammoro {point:.2f} mm/h, massimo entro 5 km {area_max:.2f} mm/h: non equivalenti.")

    primary = data.get("primary_station") or {}
    if primary.get("status") == "test":
        if primary.get("excluded_from_analysis") is not True:
            add("primary_station", "error", "Stazione in test usata nei calcoli prima di validazione.")
        else:
            add("primary_station", "warning", "Feed MeteoGiammoro non validato: la stazione rimane esclusa.")
    official = data.get("alert") or {}
    if official.get("regional_status") == "unavailable":
        add("regional_alert", "warning",
            "Fonte ufficiale regionale non accessibile; verificare avviso manualmente, senza presumere verde.")
        if official.get("level_class") not in ("unknown", None):
            add("regional_alert_safety", "warning",
                "Livello disponibile da fonte diversa: verificare esplicitamente fonte e validità.")
    if official.get("level_class") == "unknown":
        add("official_alert_uncertain", "warning",
            "Livello ufficiale non confermato: consultare le fonti della Protezione Civile.")

    errors = [row for row in checks if row["status"] == "error"]
    warnings = [row for row in checks if row["status"] == "warning"]
    return {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data_timestamp": (data.get("meta") or {}).get("last_check_iso"),
        "status": "inconsistent" if errors else "needs_review" if warnings else "ok",
        "checks": checks,
        "error_count": len(errors),
        "warning_count": len(warnings),
        "mode": "read_only",
        "note": "La diagnostica non modifica il nowcast e non è una validazione osservativa del cielo.",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data.json")
    parser.add_argument("--output", default="diagnostics/weather_consistency.json")
    args = parser.parse_args()
    source = json.loads(Path(args.data).read_text(encoding="utf-8"))
    report = audit(source)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Coerenza meteo: {report['status']}; {report['error_count']} errori, "
          f"{report['warning_count']} elementi da verificare")
    return 0  # Diagnostics must not block publication or silently change alerts.


if __name__ == "__main__":
    raise SystemExit(main())
