#!/usr/bin/env python3
"""Nowcasting v4: radar multi-cella/multi-frame + LTG/LAMPINET DPC; mappa Blitzortung esterna."""
from __future__ import annotations

import argparse
import json
import math
import re
from datetime import datetime
from pathlib import Path

import approaching_cells
import lightning_mtg_li
import nowcast_v2 as v2
import quality_guard


def sanitize_territory_metrics(data: dict) -> None:
    """Evita di presentare un dew point incoerente con la temperatura mostrata."""
    metrics = ((data.get("territory", {}) or {}).get("metrics", {}) or {})
    temp = metrics.get("temperature", {}) or {}
    humidity = metrics.get("humidity", {}) or {}
    dew = metrics.get("dew_point", {}) or {}

    temp_source = str(temp.get("quality") or "").strip()
    humidity_source = str(humidity.get("quality") or "").strip()
    try:
        temp_value = float(temp.get("value")) if temp.get("value") is not None else None
        dew_value = float(dew.get("value")) if dew.get("value") is not None else None
    except (TypeError, ValueError):
        temp_value = dew_value = None

    mixed_sources = bool(temp_source and humidity_source and temp_source != humidity_source)
    physically_invalid = bool(temp_value is not None and dew_value is not None and dew_value > temp_value + 0.05)
    if mixed_sources or physically_invalid:
        dew["value"] = None
        dew["quality"] = "non disponibile: temperatura e umidità da fonti diverse" if mixed_sources else "scartato: valore incoerente con la temperatura"
        metrics["dew_point"] = dew


def hazard_score(candidate: dict, product: str) -> float:
    """Punteggio della rilevanza locale per Giammoro, distinto dal tracking."""
    try:
        distance = max(0.0, float(candidate.get("distance_km", 999.0)))
        peak = max(0.0, float(candidate.get("peak_value", 0.0)))
        pixels = max(1.0, float(candidate.get("pixels", 1.0)))
    except (TypeError, ValueError):
        return 0.0
    base = 1.0 if str(product).upper() == "SRI" else 30.0
    intensity = peak / base
    proximity_penalty = 1.0 + (distance / 8.0) ** 2
    return intensity * math.sqrt(pixels) / proximity_penalty


def attach_hazard_cells(data: dict) -> None:
    """Espone separatamente la cella tracciata e quella più rilevante localmente."""
    tr = data.get("nowcast_tracking", {}) or {}
    if tr.get("status") != "detected":
        return

    tracked = dict(tr.get("cell", {}) or {})
    if not tracked:
        return
    tr["tracked_cell"] = tracked

    candidates = [dict(c) for c in (tr.get("candidates", []) or []) if isinstance(c, dict)]
    if not candidates:
        hazard = dict(tracked)
        hazard["hazard_score"] = round(hazard_score(hazard, tr.get("product", "SRI")), 3)
    else:
        for cand in candidates:
            cand["hazard_score"] = round(hazard_score(cand, tr.get("product", "SRI")), 3)
        hazard = max(candidates, key=lambda c: c.get("hazard_score", 0.0))
        hazard.pop("relevance", None)

    tr["hazard_cell"] = hazard
    same = tracked.get("lat") == hazard.get("lat") and tracked.get("lon") == hazard.get("lon")
    tr["hazard_same_as_tracked"] = same
    tr["hazard_note"] = (
        "La cella di pericolo locale coincide con la cella tracciata."
        if same
        else "La cella più rilevante per Giammoro è diversa dalla cella mantenuta dal tracking temporale."
    )


def _latest_track_interval_minutes(tr: dict) -> float | None:
    history = tr.get("track_history", []) or []
    if len(history) < 2:
        return None
    try:
        older = datetime.fromisoformat(str(history[-2].get("timestamp")))
        newer = datetime.fromisoformat(str(history[-1].get("timestamp")))
        return max(0.0, (newer - older).total_seconds() / 60.0)
    except (TypeError, ValueError):
        return None


def assess_tracking_quality(data: dict) -> dict:
    """Qualifica l'associazione radar e invalida proiezioni troppo fragili."""
    tr = data.get("nowcast_tracking", {}) or {}
    assoc = tr.get("association", {}) or {}
    motion = tr.get("motion", {}) or {}
    interval = _latest_track_interval_minutes(tr)
    penalty = 0
    reasons: list[str] = []
    status = "good"

    if tr.get("status") != "detected" or assoc.get("status") in {"no_candidate", None}:
        quality = {
            "status": "unavailable",
            "penalty_points": 0,
            "latest_interval_minutes": None,
            "reasons": ["nessuna cella tracciabile"] if tr.get("status") != "detected" else [],
        }
        tr["track_quality"] = quality
        data.setdefault("nowcast_evidence", {})["tracking_quality"] = "Tracking radar non disponibile: nessuna cella tracciabile."
        return quality

    if assoc.get("status") == "ambiguous":
        quality = {
            "status": "suspect",
            "penalty_points": 18,
            "latest_interval_minutes": interval,
            "reasons": ["associazione ambigua: nuclei vicini con punteggi equivalenti"],
        }
        motion["status"] = "ambiguous_association"
        motion["approaching"] = False
        motion["eta_minutes"] = None
        motion["closest_approach_km"] = None
        motion["closest_approach_minutes"] = None
        tr["track_quality"] = quality
        data.setdefault("nowcast_evidence", {})["tracking_quality"] = (
            "Associazione non univoca: traiettoria precedente interrotta, "
            "nessuna proiezione o ETA validati."
        )
        return quality

    try:
        implied = float(assoc.get("implied_speed_kmh")) if assoc.get("implied_speed_kmh") is not None else None
    except (TypeError, ValueError):
        implied = None
    try:
        pred_error = float(assoc.get("predicted_error_km")) if assoc.get("predicted_error_km") is not None else None
    except (TypeError, ValueError):
        pred_error = None
    try:
        assoc_score = float(assoc.get("score")) if assoc.get("score") is not None else None
    except (TypeError, ValueError):
        assoc_score = None
    try:
        residual = float(motion.get("fit_residual_km")) if motion.get("fit_residual_km") is not None else None
    except (TypeError, ValueError):
        residual = None

    if assoc.get("status") == "matched":
        if implied is not None and interval is not None and interval <= 15 and implied > 90:
            status = "suspect"
            penalty += 18
            reasons.append(f"salto tra frame equivalente a {implied:.0f} km/h in {interval:.0f} min")
        elif implied is not None and implied > 75:
            status = "degraded"
            penalty += 8
            reasons.append(f"velocità implicita elevata ({implied:.0f} km/h)")

        if pred_error is not None and pred_error > 8:
            status = "suspect" if pred_error > 12 else ("degraded" if status == "good" else status)
            penalty += 6
            reasons.append(f"errore associazione {pred_error:.1f} km")
        if assoc_score is not None and assoc_score > 15:
            if status == "good":
                status = "degraded"
            penalty += 4
            reasons.append(f"score associazione {assoc_score:.1f}")
        if residual is not None and residual > 5:
            if status == "good":
                status = "degraded"
            penalty += 6
            reasons.append(f"residuo traiettoria {residual:.1f} km")

    if status == "suspect":
        motion["status"] = "suspect_association"
        motion["approaching"] = False
        motion["eta_minutes"] = None
        motion["closest_approach_km"] = None
        motion["closest_approach_minutes"] = None
        note = str((data.get("nowcast", {}) or {}).get("note") or "")
        note = re.sub(r"; movimento [^.;]+", "; traiettoria non validata per associazione tra frame dubbia", note)
        note = re.sub(r"\s*In avvicinamento; minima distanza proiettata ~[^.]+\.", "", note)
        data.setdefault("nowcast", {})["note"] = note.strip()

    quality = {
        "status": status,
        "penalty_points": min(30, penalty),
        "latest_interval_minutes": None if interval is None else round(interval, 1),
        "reasons": reasons,
    }
    tr["track_quality"] = quality
    data.setdefault("nowcast_evidence", {})["tracking_quality"] = (
        "Tracking radar coerente."
        if status == "good"
        else "Qualità tracking ridotta: " + "; ".join(reasons) + "."
    )
    return quality


def _confidence_label(score: int) -> str:
    return "Bassa" if score < 40 else "Media" if score < 65 else "Alta" if score < 85 else "Molto alta"


def calibrate_confidence(data: dict) -> None:
    """Riduce la confidenza quando la continuità del track è debole."""
    conf = data.get("analysis_confidence", {}) or {}
    tr = data.get("nowcast_tracking", {}) or {}
    quality = tr.get("track_quality", {}) or {}
    try:
        score = int(round(float(conf.get("score", 0))))
    except (TypeError, ValueError):
        return

    penalty = int(quality.get("penalty_points") or 0)
    adjusted = max(0, score - penalty)
    if quality.get("status") == "suspect":
        adjusted = min(adjusted, 75)

    conf.setdefault("components", {})["tracking_quality_adjustment"] = -penalty
    conf["score"] = adjusted
    conf["label"] = _confidence_label(adjusted)
    status = quality.get("status", "unknown")
    conf["note"] = (
        "Confidenza nowcasting da freschezza radar, rilevamento celle, qualità del tracking, "
        "cross-check radar, stazioni, modelli e LTG/LAMPINET quando disponibile. "
        f"Qualità tracking: {status}."
    )
    data["analysis_confidence"] = conf


def refresh_runtime_text(data: dict) -> None:
    """Allinea le descrizioni tecniche alle sorgenti realmente operative."""
    territory = data.get("territory", {}) or {}
    territory["summary"] = (
        "Stima territoriale automatica; nel nowcasting hanno priorità Radar-DPC, "
        "osservazioni LTG/LAMPINET disponibili e altre misure verificate."
    )

    for row in data.get("models", []) or []:
        if row.get("horizon") == "0–3 h":
            row["models"] = "Radar-DPC · LTG/LAMPINET DPC · stazioni locali · modelli sul punto"
            row["signal"] = "Osservazioni prioritarie; modelli a supporto"
            row["agreement"] = "nowcasting osservativo"
            row["note"] = "Radar e LTG/LAMPINET vengono acquisiti dalla Protezione Civile quando disponibili; la mappa Blitzortung è solo per consultazione."

    reasoning = data.get("reasoning", {}) or {}
    reasoning["description"] = (
        "Il backend acquisisce stazioni, modelli, prodotti Radar-DPC e LTG/LAMPINET quando disponibili, "
        "e allerte ufficiali. Giammoro resta il punto di riferimento; le stazioni vicine sono supporto separato. "
        "Nel 0–3 h hanno priorità osservazioni verificate, radar e tracking; la cella tracciata è distinta dalla cella di pericolo locale. "
        "Le proiezioni del tracking vengono declassate quando l'associazione fra frame è poco coerente. "
        "Oltre il brevissimo termine vengono confrontati modelli ed ensemble."
    )

    sources = data.setdefault("sources", [])
    sources[:] = [name for name in sources if "EUMETSAT MTG Lightning Imager" not in str(name) or data.get("mtg_li", {}).get("status") == "ok"]


def use_validated_satellite_lightning(data: dict, snapshot: dict) -> bool:
    """Use MTG-LI only when validated and DPC lightning cannot be used."""
    if snapshot.get("status") != "ok":
        return False
    if (data.get("lightning", {}) or {}).get("status") in {"ok", "ok_wms"}:
        return False
    data["lightning"] = snapshot
    evidence = v2.lightning_summary(snapshot)
    data.setdefault("nowcast_evidence", {})["lightning"] = evidence
    # Replace the DPC unavailable sentence, rather than presenting contradictory
    # availability statements after a successful validated satellite fallback.
    note = str((data.get("nowcast", {}) or {}).get("note") or "")
    missing_dpc = "LTG/LAMPINET non disponibile in questo ciclo; nessun dato di fulminazione viene inventato."
    if missing_dpc in note:
        data.setdefault("nowcast", {})["note"] = note.replace(missing_dpc, evidence)
    data["analysis_confidence"] = v2.enhanced_confidence(
        data, data.get("nowcast_tracking", {}) or {}, snapshot
    )
    return True


def external_lightning_map() -> dict:
    """La mappa Blitzortung non è un feed per il nowcast o per le allerte."""
    return {
        "name": "Blitzortung.org",
        "url": "https://map.blitzortung.org/#7/38.2018/15.31816",
        "role": "external_view_only",
        "used_for_nowcast": False,
        "note": "Mappa esterna per consultazione; dati non utilizzati per rischio, allerte o punteggi di confidenza.",
    }


def run(data_path: Path, previous_path: Path | None = None, history_path: Path | None = None):
    import collector

    data = v2.run(data_path, previous_path, history_path)
    previous = json.loads(previous_path.read_text(encoding="utf-8")) if previous_path and previous_path.exists() else {}
    rlat = float(collector.REF["latitude"])
    rlon = float(collector.REF["longitude"])

    data.setdefault("meta", {})["last_check_iso"] = collector.now_local().isoformat(timespec="seconds")
    attach_hazard_cells(data)
    assess_tracking_quality(data)
    approaching_cells.update(data, previous, rlat, rlon)

    # v2 ha già acquisito LTG/LAMPINET dalla Protezione Civile.
    # Blitzortung resta separata dai dati operativi, senza accessi alla sua API.
    data["external_lightning_map"] = external_lightning_map()
    # MTG-LI is exclusively read from a local snapshot. No satellite network I/O here.
    mtg_li = lightning_mtg_li.read_snapshot()
    data["mtg_li"] = mtg_li
    data.setdefault("nowcast_evidence", {})["mtg_li"] = lightning_mtg_li.snapshot_note(mtg_li)
    use_validated_satellite_lightning(data, mtg_li)
    if mtg_li["status"] == "ok":
        source = lightning_mtg_li.SOURCE
        sources = data.setdefault("sources", [])
        if source not in sources:
            sources.append(source)

    sanitize_territory_metrics(data)
    quality_guard.guard_alert_quality(data)
    quality_guard.sanitize_latest_change(data, previous)
    quality_guard.update_pressure_trend(data, previous)
    quality_guard.refresh_pressure_evidence(data)
    refresh_runtime_text(data)
    calibrate_confidence(data)

    data_path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if history_path:
        history_path.write_text(json.dumps(data.get("history", []), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return data


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--data", default="data.json")
    p.add_argument("--previous")
    p.add_argument("--history", default="history.json")
    a = p.parse_args()
    run(Path(a.data), Path(a.previous) if a.previous else None, Path(a.history) if a.history else None)
    print("Nowcast v4: radar multi-frame + hazard locale + LTG/LAMPINET DPC; Blitzortung solo consultazione")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
