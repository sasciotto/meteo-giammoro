#!/usr/bin/env python3
"""Correzioni runtime conservative per testi relativi, stato dati e pioggia locale."""
from __future__ import annotations

import argparse
import json
import math
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import collector

TZ = ZoneInfo("Europe/Rome")
PREVIOUS_PATH = Path("/tmp/data-previous.json")
LOCAL_HISTORY_MINUTES = 180


def _num(value) -> float | None:
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError):
        return None


def _title_dates(title: str) -> tuple[date, date] | None:
    m = re.search(r"(\d{1,2})\s*[-–]\s*(\d{1,2})/(\d{1,2})/(\d{4})", title or "")
    if m:
        d1, d2, month, year = map(int, m.groups())
        try:
            return date(year, month, d1), date(year, month, d2)
        except ValueError:
            return None
    m = re.search(r"(\d{1,2})/(\d{1,2})\s*[-–]\s*(\d{1,2})/(\d{1,2})/(\d{4})", title or "")
    if m:
        d1, m1, d2, m2, year = map(int, m.groups())
        try:
            return date(year, m1, d1), date(year, m2, d2)
        except ValueError:
            return None
    return None


def _display_day(target: date, today: date) -> str:
    if target == today:
        return f"oggi {target:%d/%m}"
    if target == today + timedelta(days=1):
        return f"domani {target:%d/%m}"
    return target.strftime("%d/%m")


def _parse_date(value) -> date | None:
    try:
        return date.fromisoformat(str(value)) if value else None
    except (TypeError, ValueError):
        return None


def _parse_datetime(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value)) if value else None
    except (TypeError, ValueError):
        return None


def normalize_alert_relative_day(data: dict, now: datetime | None = None) -> None:
    """Mostra il giorno corrente dell'avviso quando è presente, non il primo giorno storico."""
    alert = data.get("alert", {}) or {}
    national = alert.get("national_validation", {}) or {}
    records = national.get("records", []) or []
    dates = _title_dates(str(alert.get("title") or ""))
    if not dates or not records:
        return

    now = now or datetime.now(TZ)
    today = now.astimezone(TZ).date() if now.tzinfo else now.date()
    mapping = {"oggi": dates[0], "domani": dates[1]}
    target_dates: list[date] = []

    for row in records:
        if not isinstance(row, dict):
            continue
        original = str(row.get("original_day") or row.get("day") or "").lower().strip()
        target = _parse_date(row.get("target_date"))
        if target is None:
            if original.startswith("oggi"):
                target = mapping["oggi"]
            elif original.startswith("domani"):
                target = mapping["domani"]
        if target is None:
            continue
        if not row.get("original_day"):
            row["original_day"] = original
        row["target_date"] = target.isoformat()
        row["day"] = _display_day(target, today)
        if row.get("level_class") == alert.get("level_class"):
            target_dates.append(target)

    if not target_dates:
        return

    unique_dates = sorted(set(target_dates))
    if today in unique_dates:
        target = today
    else:
        future = [item for item in unique_dates if item > today]
        target = min(future) if future else max(unique_dates)

    display = _display_day(target, today)
    old_label = str(alert.get("level_label") or "")
    base_label = re.sub(r"\s*\([^)]*\)\s*$", "", old_label).strip() or "Allerta"
    new_label = f"{base_label} ({display})"
    alert["level_label"] = new_label
    alert["validity"] = display
    text = str(alert.get("text") or "")
    if old_label and old_label in text:
        alert["text"] = text.replace(old_label, new_label)
    national["level_label"] = new_label
    national["validity"] = display
    alert["national_validation"] = national


def expire_stale_radar_change(data: dict, now: datetime | None = None) -> None:
    """Chiude una segnalazione radar che ha superato valid_until senza riconferma."""
    change = data.get("latest_change", {}) or {}
    if change.get("event_type") != "radar_approach":
        return
    if str(change.get("status") or "") not in {"active", "pending_confirmation"}:
        return

    valid_until = _parse_datetime(change.get("valid_until"))
    if valid_until is None:
        return
    now = now or datetime.now(TZ)
    if now.tzinfo is None and valid_until.tzinfo is not None:
        now = now.replace(tzinfo=TZ)
    elif now.tzinfo is not None and valid_until.tzinfo is None:
        valid_until = valid_until.replace(tzinfo=now.tzinfo)
    if now <= valid_until:
        return

    title = "Segnalazione radar precedente conclusa"
    change["title"] = title
    change["text"] = "La precedente indicazione di avvicinamento non è stata confermata entro la finestra di validità."
    change["window"] = "evento concluso"
    change["status"] = "expired"
    change["resolved_at"] = now.isoformat(timespec="seconds")
    data["latest_change"] = change

    history = [item for item in (data.get("history", []) or []) if isinstance(item, dict)]
    if not history or str(history[0].get("text") or "") != title:
        data["history"] = ([{"time": now.strftime("%d/%m/%Y %H:%M"), "text": title}] + history)[:50]


def _normalized_signal_label(value) -> str:
    text = str(value or "").lower().replace("–", "-").replace("—", "-")
    text = re.sub(r"\s*\([^)]*\)\s*", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def resolve_obsolete_nowcast_change(data: dict, now: datetime | None = None) -> None:
    """Chiude una variazione 0–3 h quando il livello corrente non coincide più con il target annunciato."""
    change = data.get("latest_change", {}) or {}
    if str(change.get("status") or "") in {"expired", "resolved"}:
        return
    title = str(change.get("title") or "")
    if "→" not in title or not re.match(r"^(Aumento|Riduzione) del segnale 0[–-]3 h:", title):
        return

    target = title.rsplit("→", 1)[-1].strip()
    current = str((data.get("nowcast", {}) or {}).get("label") or "").strip()
    if not target or not current or _normalized_signal_label(target) == _normalized_signal_label(current):
        return

    now = now or datetime.now(TZ)
    previous_title = title
    closed_title = "Segnalazione 0–3 h precedente conclusa"
    data["latest_change"] = {
        **change,
        "title": closed_title,
        "text": f"La variazione precedente non rappresenta più il quadro corrente, ora {current}.",
        "window": "evento concluso",
        "confidence": "—",
        "evidence": f"Segnalazione precedente: {previous_title}. Stato 0–3 h corrente: {current}.",
        "event_type": "nowcast_change",
        "status": "resolved",
        "resolved_at": now.isoformat(timespec="seconds"),
    }
    history = [item for item in (data.get("history", []) or []) if isinstance(item, dict)]
    if not history or str(history[0].get("text") or "") != closed_title:
        data["history"] = ([{"time": now.strftime("%d/%m/%Y %H:%M"), "text": closed_title}] + history)[:50]


def _radar_stat_max(data: dict, product: str, radius: int) -> float | None:
    """Read only recent, locally sampled radar maxima (never old successful downloads).

    VMI is reflectivity in dBZ, not an SRI precipitation intensity in mm/h.
    The units are interpreted separately by refine_home_nowcast_radar().
    """
    row = (((data.get("dpc_observations", {}) or {}).get("products", {}) or {}).get(product, {}) or {})
    age = _num(row.get("age_minutes"))
    if (not row.get("ok") or not row.get("timestamp")
            or age is None or not 0 <= age <= 35):
        return None
    for stat in row.get("stats", []) or []:
        try:
            if int(stat.get("radius_km", -1)) != radius:
                continue
            if stat.get("coverage") == "no_valid_pixels" or _num(stat.get("count")) == 0:
                return None
            return _num(stat.get("max"))
        except (TypeError, ValueError):
            continue
    return None


def refine_home_nowcast_radar(data: dict) -> None:
    """Distingue eco radar nell'area vasta dalla distanza del nucleo strutturato/tracciabile."""
    simple = ((data.get("home_summary", {}) or {}).get("nowcast_simple", {}) or {})
    indicators = simple.get("indicators", {}) or {}
    if not simple or not indicators:
        return

    sri15 = _radar_stat_max(data, "SRI", 15)
    sri30 = _radar_stat_max(data, "SRI", 30)
    vmi15 = _radar_stat_max(data, "VMI", 15)
    vmi30 = _radar_stat_max(data, "VMI", 30)

    # Do not infer surface rainfall from VMI alone: maximum reflectivity
    # can occur aloft without local precipitation measured at ground level.
    vmi_only = False
    if (sri15 or 0) >= 5:
        indicators["radar"] = "Eco precipitativo SRI intenso entro ~15 km"
    elif (sri30 or 0) >= 3:
        indicators["radar"] = "Eco precipitativo SRI entro ~30 km"
    elif (sri30 or 0) > 0.2:
        indicators["radar"] = "Eco precipitativo SRI debole entro ~30 km"
    elif (vmi15 or 0) >= 40:
        indicators["radar"] = "Riflettività VMI elevata entro ~15 km"
        vmi_only = True
    elif (vmi30 or 0) >= 35:
        indicators["radar"] = "Riflettività VMI elevata entro ~30 km"
        vmi_only = True
    elif (vmi30 or 0) >= 20:
        indicators["radar"] = "Riflettività VMI entro ~30 km"
        vmi_only = True

    if vmi_only:
        note = ("La riflettività radar VMI non conferma pioggia al suolo "
                "né l'avvicinamento di un nucleo tracciabile.")
        detail = str(simple.get("detail") or "")
        if note not in detail:
            simple["detail"] = (detail + " " + note).strip()

    tracking = data.get("nowcast_tracking", {}) or {}
    distances = []
    for candidate in tracking.get("candidates", []) or []:
        if not isinstance(candidate, dict):
            continue
        value = _num(candidate.get("distance_km"))
        if value is not None:
            distances.append(value)
    if distances:
        nearest_trackable = min(distances)
        if nearest_trackable <= 50:
            indicators["distance"] = f"Nucleo tracciabile ~{nearest_trackable:.0f} km"

    simple["indicators"] = indicators
    data.setdefault("home_summary", {})["nowcast_simple"] = simple


def _load_previous(path: Path = PREVIOUS_PATH) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _stat(product: dict, radius: int) -> dict:
    if not isinstance(product, dict) or not product.get("ok"):
        return {}
    for row in product.get("stats", []) or []:
        try:
            if int(row.get("radius_km", -1)) == radius:
                return row if isinstance(row, dict) else {}
        except (TypeError, ValueError):
            continue
    return {}


def _compact_radar_context(product: dict) -> dict:
    out = {"timestamp": product.get("timestamp"), "age_minutes": product.get("age_minutes")}
    for radius in (1, 3, 5):
        row = _stat(product, radius)
        out[str(radius)] = {
            "point": _num(row.get("point")),
            "max": _num(row.get("max")),
            "mean": _num(row.get("mean")),
            "p90": _num(row.get("p90")),
            "count": row.get("count") if isinstance(row.get("count"), int) else None,
            "coverage": row.get("coverage") if row.get("coverage") in {
                "valid_pixels", "no_valid_pixels", "outside_raster"
            } else "unknown",
            "diagnostics": {
                key: value for key, value in (row.get("diagnostics") or {}).items()
                if key in {"raster_crs", "raster_width", "raster_height",
                           "raster_nodata_defined", "window_pixels", "valid_pixels"}
            },
        }
    return out


def _fetch_local_product(data: dict, product_name: str) -> tuple[dict, str | None]:
    row = ((data.get("dpc_observations") or {}).get("products") or {}).get(product_name) or {}
    if not row.get("ok"):
        return {}, "unavailable"
    return dict(row), None


def _current_precipitation(row: dict) -> float | None:
    current = row.get("current", {}) or {}
    precipitation = _num(current.get("precipitation"))
    if precipitation is not None:
        return max(0.0, precipitation)
    rain = _num(current.get("rain"))
    showers = _num(current.get("showers"))
    parts = [value for value in (rain, showers) if value is not None]
    return max(0.0, sum(parts)) if parts else None


def _model_precipitation_signal(data: dict) -> dict:
    amounts: list[tuple[str, float]] = []
    current_amounts: list[tuple[str, float]] = []
    for row in data.get("model_details", []) or []:
        if not isinstance(row, dict) or not row.get("ok"):
            continue
        label = str(row.get("label") or "modello")
        amount = _num(((row.get("next_0_3h", {}) or {}).get("precip_sum")))
        if amount is not None:
            amounts.append((label, amount))
        current_amount = _current_precipitation(row)
        if current_amount is not None:
            current_amounts.append((label, current_amount))

    wet = [(label, amount) for label, amount in amounts if amount >= 0.2]
    notable = [(label, amount) for label, amount in amounts if amount >= 0.5]
    current_wet = [(label, amount) for label, amount in current_amounts if amount >= 0.1]
    if len(wet) >= 3:
        status = "supported"
        label = "Pioggia possibile"
    elif notable or len(wet) >= 2:
        status = "weak"
        label = "Possibili piovaschi"
    else:
        status = "low"
        label = "Segnale modellistico basso"

    return {
        "status": status,
        "label": label,
        "available_models": len(amounts),
        "wet_models": len(wet),
        "notable_models": len(notable),
        "current_available_models": len(current_amounts),
        "current_wet_models": len(current_wet),
        "max_current_precip_mm": round(max((amount for _, amount in current_amounts), default=0.0), 2),
        "max_precip_0_3h_mm": round(max((amount for _, amount in amounts), default=0.0), 1),
        "current_signals": [{"model": model, "current_precip_mm": round(amount, 2)} for model, amount in current_wet],
        "signals": [{"model": model, "precip_0_3h_mm": round(amount, 1)} for model, amount in wet],
        "semantic": "precipitation_presence_not_impact",
    }


def _has_usable_radar(product: dict, max_age_minutes: int) -> bool:
    """Un prodotto scaricato non prova copertura su Giammoro: servono campioni e freschezza."""
    if not isinstance(product, dict) or not product.get("ok") or not product.get("timestamp"):
        return False
    age = _num(product.get("age_minutes"))
    if age is None or not 0 <= age <= max_age_minutes:
        return False
    # Detection uses only the inner two radii. A valid outer ring alone is insufficient.
    for radius in (1, 3):
        row = _stat(product, radius)
        if row.get("count") == 0:
            continue
        if any(_num(row.get(metric)) is not None for metric in ("point", "max", "mean", "p90")):
            return True
    return False


def _radar_local_detected(sri: dict) -> tuple[bool, str]:
    r1 = _stat(sri, 1)
    r3 = _stat(sri, 3)
    point = _num(r1.get("point"))
    p90_1 = _num(r1.get("p90")) or 0.0
    mean_1 = _num(r1.get("mean")) or 0.0
    max_1 = _num(r1.get("max")) or 0.0
    p90_3 = _num(r3.get("p90")) or 0.0
    mean_3 = _num(r3.get("mean")) or 0.0
    max_3 = _num(r3.get("max")) or 0.0

    if point is not None and point >= 0.2:
        return True, "pixel radar sul punto"
    if p90_1 >= 0.2 or (mean_1 >= 0.1 and max_1 >= 0.5):
        return True, "segnale radar coerente entro ~1 km"
    if p90_3 >= 0.5 and mean_3 >= 0.1 and max_3 >= 1.0:
        return True, "segnale radar diffuso entro ~3 km"
    return False, "nessun segnale radar locale coerente"


def _recent_accumulation_signal(srt1: dict) -> bool:
    r1 = _stat(srt1, 1)
    r3 = _stat(srt1, 3)
    point = _num(r1.get("point"))
    if point is not None and point >= 0.2:
        return True
    p90_1 = _num(r1.get("p90")) or 0.0
    mean_1 = _num(r1.get("mean")) or 0.0
    max_1 = _num(r1.get("max")) or 0.0
    p90_3 = _num(r3.get("p90")) or 0.0
    mean_3 = _num(r3.get("mean")) or 0.0
    max_3 = _num(r3.get("max")) or 0.0
    return bool(
        p90_1 >= 0.1
        or (mean_1 >= 0.05 and max_1 >= 0.2)
        or (p90_3 >= 0.2 and mean_3 >= 0.05 and max_3 >= 0.5)
    )


def _merge_local_history(previous: dict, snapshot: dict, now: datetime) -> list[dict]:
    old = (((previous.get("local_precipitation", {}) or {}).get("history", [])) or [])
    rows = [row for row in old if isinstance(row, dict)]
    rows.append(snapshot)
    cutoff = now - timedelta(minutes=LOCAL_HISTORY_MINUTES)
    merged: dict[str, dict] = {}
    for row in rows:
        stamp = _parse_datetime(row.get("timestamp"))
        if stamp is None:
            continue
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=TZ)
        if stamp < cutoff:
            continue
        merged[stamp.isoformat(timespec="minutes")] = row
    return [merged[key] for key in sorted(merged)]


def update_local_precipitation(data: dict, previous: dict | None = None, now: datetime | None = None) -> None:
    """Costruisce un contesto pioggia locale multi-raggio senza spacciare l'area per misura sul punto."""
    now = now or datetime.now(TZ)
    previous = previous or {}
    sri, sri_error = _fetch_local_product(data, "SRI")
    srt1, srt_error = _fetch_local_product(data, "SRT1")
    for product in (sri, srt1):
        if product.get("time_ms") is not None:
            product["age_minutes"] = (now.timestamp() * 1000 - product["time_ms"]) / 60000
    sri_valid = _has_usable_radar(sri, max_age_minutes=35)
    srt1_valid = _has_usable_radar(srt1, max_age_minutes=90)
    detected, detection_basis = (
        _radar_local_detected(sri) if sri_valid
        else (None, "copertura radar locale non verificabile: campioni SRI mancanti o obsoleti")
    )
    recent_accumulation = _recent_accumulation_signal(srt1) if srt1_valid else None

    snapshot = {
        "timestamp": now.isoformat(timespec="minutes"),
        "rain_detected": detected,
        "observation_valid": sri_valid,
        "recent_accumulation": recent_accumulation,
        "sri_valid": sri_valid,
        "srt1_valid": srt1_valid,
        "basis": detection_basis,
        "sri": _compact_radar_context(sri),
        "srt1": _compact_radar_context(srt1),
    }
    history = _merge_local_history(previous, snapshot, now)
    recent_detected_rows = []
    for row in history:
        stamp = _parse_datetime(row.get("timestamp"))
        if stamp is None:
            continue
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=TZ)
        if now - stamp <= timedelta(minutes=75) and bool(row.get("rain_detected")):
            recent_detected_rows.append(row)

    if detected is True:
        observation_status = "active"
        observation_label = "Eco di precipitazione rilevato dal radar nell'area di Giammoro"
    elif recent_detected_rows or recent_accumulation is True:
        observation_status = "recent"
        observation_label = "Pioggia rilevata recentemente nell'area"
    elif detected is None:
        observation_status = "unavailable"
        observation_label = "Dato radar locale non disponibile: pioggia non verificabile"
    else:
        observation_status = "dry"
        observation_label = "Nessuna pioggia locale rilevata ora"

    last_detected_at = None
    if recent_detected_rows:
        last_detected_at = recent_detected_rows[-1].get("timestamp")
    elif detected:
        last_detected_at = snapshot["timestamp"]

    model_signal = _model_precipitation_signal(data)
    data["local_precipitation"] = {
        "generated_at": now.isoformat(timespec="seconds"),
        "status": observation_status,
        "label": observation_label,
        "observation_valid": sri_valid,
        "coverage_status": "verified" if sri_valid else "unavailable",
        "observation_basis": "Radar-DPC multi-raggio 1/3/5 km + persistenza temporale",
        # A radar pixel estimate is not an on-site rain gauge measurement.
        "point_measurement_available": False,
        "radar_point_pixel_available": bool(_num(_stat(srt1, 1).get("point")) is not None),
        "area_values_are_not_point_measurements": True,
        "last_detected_at": last_detected_at,
        "current_detection_basis": detection_basis,
        "recent_accumulation_signal": recent_accumulation,
        "radar": {"sri": _compact_radar_context(sri), "srt1": _compact_radar_context(srt1)},
        "forecast_0_3h": model_signal,
        "impact_level": (data.get("nowcast", {}) or {}).get("level"),
        "history": history,
        "errors": [item for item in (sri_error, srt_error) if item],
        "note": (
            "La presenza di pioggia e l'impatto sono separati. I valori areali entro 1/3/5 km non sono accumuli puntuali. "
            + ("Copertura SRI non verificabile: non è possibile concludere che l'area sia asciutta."
               if not sri_valid else "La copertura SRI contiene campioni validi e recenti.")
        ),
    }

    simple = ((data.get("home_summary", {}) or {}).get("nowcast_simple", {}) or {})
    if not simple:
        return
    indicators = simple.setdefault("indicators", {})
    tracking = data.get("nowcast_tracking") or {}
    age = _num(tracking.get("age_minutes"))
    near_cell = (tracking.get("status") == "detected" and age is not None and 0 <= age <= 35
                 and any(isinstance(c, dict) and (d := _num(c.get("distance_km"))) is not None
                         and 0 <= d <= 30 for c in tracking.get("candidates") or []))
    li = data.get("lightning") or {}
    li_age = _num(li.get("age_minutes"))
    flashes = _num((((li.get("radii") or {}).get("30")) or {}).get("flash_count"))
    electrical = (li.get("status") == "ok" and li_age is not None and 0 <= li_age <= 35
                  and flashes is not None and flashes > 0)
    if (observation_status in {"recent", "unavailable"} and
            (electrical or near_cell or (simple.get("status") == "incoming"
                                         and age is not None and 0 <= age <= 35))):
        # Do not let a missing SRI scan or old accumulation erase other live signals.
        if not sri_valid:
            simple["detail"] = "La pioggia attuale su Giammoro non è verificabile con SRI."
    elif observation_status == "active":
        simple["status"] = "active"
        simple["title"] = "Fenomeni vicini o in corso"
        if detection_basis == "pixel radar sul punto":
            simple["text"] = (
                "Eco di precipitazione nel pixel radar di Giammoro. "
                "Non equivale a una misura di pioggia al suolo."
            )
        else:
            simple["text"] = (
                f"Eco radar di precipitazione nell'intorno di Giammoro ({detection_basis}). "
                "La pioggia sul punto non è confermata."
            )
        simple["detail"] = (
            "Osservazione radar areale SRI, non pluviometro locale; "
            "gli echi deboli non costituiscono necessariamente un nucleo tracciabile."
        )
        indicators["radar"] = "Eco radar locale (areale)"
        weak_echoes = ((data.get("nowcast_tracking", {}) or {}).get("sri_weak_echoes") or [])
        nearby_weak = sorted(
            ((distance, _num(echo.get("peak_value")))
             for echo in weak_echoes if isinstance(echo, dict)
             if (distance := _num(echo.get("distance_km"))) is not None
             and 0 <= distance <= 15),
            key=lambda row: row[0],
        )
        if nearby_weak:
            weak_distance, weak_peak = nearby_weak[0]
            indicators["eco_debole"] = f"Eco SRI debole a ~{weak_distance:.0f} km"
            simple["detail"] += (
                f" Eco radar debole a circa {weak_distance:.1f} km "
                "sotto la soglia del nucleo tracciabile; nessuna traiettoria deducibile."
            )
    elif observation_status == "recent":
        simple["status"] = "watch"
        simple["title"] = "Da monitorare"
        simple["text"] = (
            "Pioggia rilevata recentemente nell'area; la situazione corrente non è verificabile per assenza di campioni SRI."
            if detected is None else
            "Pioggia rilevata recentemente nell'area di Giammoro; al momento il segnale radar locale è cessato o attenuato."
        )
        if model_signal["status"] in {"weak", "supported"}:
            simple["text"] += " Restano possibili altri piovaschi nelle prossime 3 ore."
        indicators["radar"] = "Pioggia recente nell'area"
    elif observation_status == "unavailable":
        if simple.get("status") != "active":
            # Radar missing must not hide an available model forecast. A model
            # prediction remains explicitly distinct from current observations.
            simple["status"] = "watch"
            available = model_signal["available_models"]
            wet = model_signal["wet_models"]
            maximum = model_signal["max_precip_0_3h_mm"]
            if available:
                if model_signal["status"] == "supported":
                    simple["title"] = "Previsione 0–3 h: pioggia possibile"
                elif model_signal["status"] == "weak":
                    simple["title"] = "Previsione 0–3 h: possibili piovaschi"
                else:
                    simple["title"] = "Previsione 0–3 h: pioggia non significativa nei modelli"
                if maximum == 0 and wet == 0:
                    prediction = (
                        f"Tutti i {available} modelli disponibili prevedono 0 mm "
                        "di precipitazioni nelle prossime 3 ore."
                    )
                else:
                    prediction = (
                        f"{wet}/{available} modelli prevedono almeno 0,2 mm "
                        f"nelle prossime 3 ore; accumulo massimo tra modelli: {maximum:.1f} mm."
                    )
                simple["text"] = (
                    prediction + " Il radar SRI non permette di verificare la pioggia "
                    "attuale su Giammoro."
                )
                simple["detail"] = (
                    "Previsione modellistica, non osservazione. Il radar locale "
                    "non è disponibile per una conferma in tempo reale."
                )
            else:
                simple["title"] = "Radar locale: dati non disponibili"
                simple["text"] = (
                    "Non sono disponibili né misure radar locali né previsioni "
                    "modellistiche 0–3 h valutabili; la pioggia attuale non è verificabile."
                )
                simple["detail"] = "Un dato mancante non equivale a zero precipitazioni."
        indicators["radar"] = (
            "SRI/SRT1: copertura non verificabile"
            if not srt1_valid else "SRI: copertura non verificabile; SRT1 disponibile"
        )
    elif model_signal["status"] in {"weak", "supported"} and simple.get("status") == "calm":
        simple["status"] = "watch"
        simple["title"] = "Da monitorare"
        simple["text"] = "Il radar è attualmente asciutto, ma i modelli mostrano un segnale di possibili piovaschi nelle prossime 3 ore."
        simple["detail"] = (
            f"Segnale modellistico di presenza: {model_signal['wet_models']}/{model_signal['available_models']} modelli; "
            "impatto previsto basso se non emergono nuovi segnali osservativi."
        )

    indicators["pioggia_locale"] = (
        "Non verificabile" if observation_status == "unavailable" else observation_label
    )
    if observation_status == "unavailable" and model_signal["available_models"]:
        maximum = model_signal["max_precip_0_3h_mm"]
        if maximum == 0 and model_signal["wet_models"] == 0:
            indicators["modelli_0_3h"] = (
                f"{model_signal['available_models']} modelli: 0 mm previsti"
            )
        else:
            indicators["modelli_0_3h"] = (
                f"{model_signal['wet_models']}/{model_signal['available_models']} "
                "modelli con almeno 0,2 mm"
            )
    else:
        indicators["modelli_0_3h"] = model_signal["label"]
    simple["indicators"] = indicators
    data.setdefault("home_summary", {})["nowcast_simple"] = simple


def apply(data: dict, now: datetime | None = None, previous: dict | None = None, update_local: bool = True) -> dict:
    now = now or datetime.now(TZ)
    normalize_alert_relative_day(data, now)
    expire_stale_radar_change(data, now)
    resolve_obsolete_nowcast_change(data, now)
    refine_home_nowcast_radar(data)
    if update_local:
        update_local_precipitation(data, previous=previous or {}, now=now)
    return data


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--data", default="data.json")
    p.add_argument("--previous", default=str(PREVIOUS_PATH))
    args = p.parse_args()
    path = Path(args.data)
    data = json.loads(path.read_text(encoding="utf-8"))
    previous = _load_previous(Path(args.previous))
    apply(data, previous=previous)
    from observation_guard import source_health
    data["source_health"] = source_health(data, previous)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
