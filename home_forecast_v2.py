#!/usr/bin/env python3
"""Sintesi home v2: fallback all'ultima previsione valida e condizioni conservative."""
from __future__ import annotations

import copy
from datetime import datetime
from statistics import median
from typing import Any

import home_forecast as base
import model_outlook

STALE_MAX_MINUTES = 360


def _parse_dt(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if value else None
    except (TypeError, ValueError):
        return None


def _local_dt(value: str | None, now: datetime) -> datetime | None:
    dt = _parse_dt(value)
    if dt is None:
        return None
    if dt.tzinfo is None and now.tzinfo is not None:
        dt = dt.replace(tzinfo=now.tzinfo)
    elif dt.tzinfo is not None and now.tzinfo is not None:
        dt = dt.astimezone(now.tzinfo)
    return dt


def _lightning_count(data: dict, radius: int) -> int | None:
    lightning = data.get("lightning", {}) or {}
    if lightning.get("status") != "ok":
        return None
    item = (lightning.get("radii", {}) or {}).get(str(radius), {}) or {}
    value = item.get("flash_count", item.get("frequency_sum"))
    number = base.num(value)
    return int(number) if number is not None and number >= 0 else None


def _cloud_consensus(data: dict, now: datetime) -> dict | None:
    """Current model sky estimate, never a measured satellite or local observation.

    Reject stale/undated points and use the same validated result on backend
    and browser instead of recomputing different cloud labels independently.
    """
    values = []
    labels = []
    for model in data.get("model_details", []) or []:
        if not isinstance(model, dict) or not model.get("ok"):
            continue
        current = model.get("current", {}) or {}
        amount = base.num(current.get("cloud_cover"))
        stamp = _local_dt(current.get("time"), now)
        if amount is None or not 0 <= amount <= 100 or stamp is None:
            continue
        age = (now - stamp).total_seconds() / 60
        if not -20 <= age <= 120:
            continue
        values.append(amount)
        labels.append(str(model.get("label") or model.get("id") or "modello"))
    if len(values) < 2:
        return None

    center = round(float(median(values)), 1)
    spread = round(max(values) - min(values), 1)
    night = now.hour >= 19 or now.hour < 7
    if spread >= 35:
        label, icon, kind = "Cielo variabile", "☁" if night else "⛅", "cloudy"
    elif center >= 80:
        label, icon, kind = "Cielo molto nuvoloso", "☁", "cloudy"
    elif center >= 45:
        label, icon, kind = "Cielo parzialmente nuvoloso", "☁" if night else "⛅", "cloudy"
    elif center >= 20:
        label, icon, kind = "Cielo poco nuvoloso", "☁" if night else "🌤", "cloudy"
    else:
        # Even two agreeing models are not proof of an observed clear sky.
        label, icon, kind = "Cielo poco nuvoloso", "☾" if night else "🌤", "calm"

    return {
        "status": "model_consensus",
        "source": "previsione multi-modello, non osservazione locale",
        "cloud_cover": center,
        "spread": spread,
        "model_count": len(values),
        "models": labels,
        "disagreement": spread >= 35,
        "label": label,
        "icon": icon,
        "kind": kind,
    }


def _nearest_radar_km(data: dict) -> float | None:
    tracking = data.get("nowcast_tracking", {}) or {}
    distances: list[float] = []
    for candidate in tracking.get("candidates", []) or []:
        if not isinstance(candidate, dict):
            continue
        distance = base.num(candidate.get("distance_km"))
        if distance is not None:
            distances.append(distance)
    if not distances:
        for key in ("hazard_cell", "tracked_cell", "cell"):
            distance = base.num((tracking.get(key, {}) or {}).get("distance_km"))
            if distance is not None:
                distances.append(distance)
                break
    return min(distances) if distances else None


def _nearest_weak_echo_km(data: dict) -> float | None:
    tracking = data.get("nowcast_tracking", {}) or {}
    echoes = tracking.get("sri_weak_echoes", tracking.get("weak_echoes", [])) or []
    distances = [
        base.num(e.get("distance_km")) for e in echoes if isinstance(e, dict)
        and base.num(e.get("peak_value")) is not None
        and base.num(e.get("peak_value")) >= 0.25
    ]
    return min((d for d in distances if d is not None and d >= 0), default=None)


def _trajectory_reliable(data: dict) -> bool:
    """Technical reliability score cannot override insufficient radar frames."""
    tracking = data.get("nowcast_tracking", {}) or {}
    motion = tracking.get("motion", {}) or {}
    quality = tracking.get("track_quality", {}) or {}
    age = base.num(tracking.get("age_minutes"))
    frames = int(base.num(motion.get("frames")) or 0)
    if not (
        tracking.get("status") == "detected"
        and age is not None and 0 <= age <= 35
        and quality.get("status") == "good"
        and frames >= 3
    ):
        return False

    score = base.num((data.get("trajectory_reliability", {}) or {}).get("score"))
    return score is None or score >= 65


def _incoming_within_three_hours(data: dict) -> bool:
    """Ritorna True solo con una traiettoria confermata e un passaggio locale entro 3 ore."""
    tracking = data.get("nowcast_tracking", {}) or {}
    motion = tracking.get("motion", {}) or {}
    if (
        motion.get("status") == "tracked"
        and motion.get("approaching")
        and _trajectory_reliable(data)
    ):
        eta = base.num(motion.get("eta_minutes"))
        closest = base.num(motion.get("closest_approach_km"))
        closest_minutes = base.num(motion.get("closest_approach_minutes"))
        if eta is not None and 0 <= eta <= 180 and (closest is None or closest <= 15):
            return True
        if (
            closest is not None
            and closest <= 15
            and closest_minutes is not None
            and 0 <= closest_minutes <= 180
        ):
            return True

    for cell in (data.get("approaching_cells", {}) or {}).get("cells", []) or []:
        if not isinstance(cell, dict) or str(cell.get("confidence") or "").lower() not in {"medium", "high"}:
            continue
        eta = base.num(cell.get("eta_minutes"))
        closest = base.num(cell.get("closest_approach_km"))
        closest_minutes = base.num(cell.get("closest_approach_minutes"))
        if eta is not None and 0 <= eta <= 180 and (closest is None or closest <= 15):
            return True
        if (
            closest is not None
            and closest <= 15
            and closest_minutes is not None
            and 0 <= closest_minutes <= 180
        ):
            return True
    return False


def _simple_indicators(
    data: dict,
    *,
    radar_fresh: bool,
    lightning_fresh: bool,
    nearest_radar: float | None,
    flashes20: int | None,
    flashes30: int | None,
    incoming: bool,
) -> dict[str, str | None]:
    tracking = data.get("nowcast_tracking", {}) or {}
    motion = tracking.get("motion", {}) or {}
    candidates = [c for c in tracking.get("candidates", []) or [] if isinstance(c, dict)]

    if not radar_fresh:
        radar = "Dato non disponibile"
    elif tracking.get("status") == "no_cell":
        weak = _nearest_weak_echo_km(data)
        radar = "Echi deboli non tracciabili" if weak is not None and weak <= 30 else "Nessun nucleo rilevante"
    elif nearest_radar is not None and nearest_radar <= 15:
        radar = "Fenomeno molto vicino"
    elif nearest_radar is not None and nearest_radar <= 30:
        radar = "Piogge nei dintorni"
    elif tracking.get("status") == "detected":
        radar = "Fenomeni più lontani"
    else:
        radar = "Nessun segnale rilevante"

    if incoming:
        trajectory = "Possibile arrivo"
    elif tracking.get("status") != "detected":
        trajectory = "Non applicabile"
    elif (
        len(candidates) == 1
        and motion.get("status") == "tracked"
        and motion.get("approaching") is False
    ):
        trajectory = "Non diretta verso Giammoro"
    elif motion.get("status") == "tracked":
        trajectory = "Nessun arrivo confermato"
    else:
        trajectory = "Non definita"

    if not lightning_fresh or flashes30 is None:
        lightning = "Dato non disponibile"
    elif flashes20 is not None and flashes20 > 0:
        lightning = "Presenti entro 20 km"
    elif flashes30 is not None and flashes30 > 0:
        lightning = "Presenti entro 30 km"
    else:
        lightning = "Assenti entro 30 km"

    distance = None
    if nearest_radar is not None and nearest_radar <= 50:
        distance = f"~{nearest_radar:.0f} km"

    return {
        "radar": radar,
        "trajectory": trajectory,
        "lightning": lightning,
        "distance": distance,
    }


def simple_nowcast(data: dict) -> dict[str, Any]:
    """Traduce il nowcasting tecnico 0–3 h in quattro stati leggibili dalla home."""
    tracking = data.get("nowcast_tracking", {}) or {}
    lightning = data.get("lightning", {}) or {}
    metrics = ((data.get("territory", {}) or {}).get("metrics", {}) or {})

    radar_age = base.num(tracking.get("age_minutes"))
    radar_fresh = tracking.get("status") in {"detected", "no_cell"} and radar_age is not None and 0 <= radar_age <= 35
    lightning_age = base.num(lightning.get("age_minutes"))
    lightning_fresh = lightning.get("status") == "ok" and lightning_age is not None and 0 <= lightning_age <= 35
    rain_1h = base.num((metrics.get("rain_1h", {}) or {}).get("value"))
    rain_available = rain_1h is not None

    nearest_radar = _nearest_radar_km(data) if radar_fresh else None
    nearest_weak = _nearest_weak_echo_km(data) if radar_fresh else None
    flashes20 = _lightning_count(data, 20) if lightning_fresh else None
    flashes30 = _lightning_count(data, 30) if lightning_fresh else None
    # Technical risk levels can reflect models, pressure or broad instability:
    # never recast them as an actual radar observation of nearby rainfall.
    incoming = radar_fresh and _incoming_within_three_hours(data)
    indicators = _simple_indicators(
        data,
        radar_fresh=radar_fresh,
        lightning_fresh=lightning_fresh,
        nearest_radar=nearest_radar,
        flashes20=flashes20,
        flashes30=flashes30,
        incoming=incoming,
    )

    detail = None
    if nearest_weak is not None and nearest_weak <= 15 and (
        nearest_radar is None or nearest_weak < nearest_radar
    ):
        detail = (
            f"Eco SRI debole a circa {nearest_weak:.0f} km, sotto la soglia del nucleo tracciabile; "
            "non conferma pioggia sul punto né una traiettoria."
        )
    elif nearest_radar is not None and nearest_radar <= 30:
        detail = f"Nucleo radar tracciabile più vicino: circa {nearest_radar:.0f} km."
    elif flashes20 is not None and flashes20 > 0:
        detail = "Fulmini rilevati entro 20 km."
    elif flashes30 is not None and flashes30 > 0:
        detail = "Fulmini rilevati entro 30 km."

    if (
        (rain_available and rain_1h >= 0.5)
        or (nearest_radar is not None and nearest_radar <= 15)
        or (flashes20 is not None and flashes20 > 0)
    ):
        if rain_available and rain_1h >= 0.5:
            text = "Pioggia già rilevata nell'area di Giammoro. Segui l'evoluzione nelle prossime ore."
        elif flashes20 is not None and flashes20 > 0:
            text = "Attività temporalesca molto vicina a Giammoro. Segui l'evoluzione nelle prossime ore."
        else:
            text = "Piogge o temporali sono molto vicini a Giammoro. Segui l'evoluzione nelle prossime ore."
        status = "active"
        title = "Fenomeni vicini o in corso"
    elif incoming:
        phenomenon = "Una zona di pioggia o temporale" if flashes30 is not None and flashes30 > 0 else "Una zona di pioggia"
        text = f"{phenomenon} potrebbe avvicinarsi a Giammoro nelle prossime 3 ore."
        status = "incoming"
        title = "Possibili fenomeni in arrivo"
    else:
        nearby = bool(
            (nearest_radar is not None and nearest_radar <= 30)
            or (flashes30 is not None and flashes30 > 0)
        )
        weak_nearby = nearest_weak is not None and nearest_weak <= 30
        if not nearby and weak_nearby:
            text = (
                "Echi di precipitazione deboli rilevati dal radar nei dintorni, "
                "ma nessun nucleo tracciabile o arrivo su Giammoro confermato."
            )
            detail = f"Eco SRI debole osservato a circa {nearest_weak:.0f} km; direzione non stimabile."
            status = "watch"
            title = "Echi deboli da monitorare"
        elif nearby and (nearest_radar is None or nearest_radar > 30):
            text = "Fulmini rilevati nei dintorni, entro 30 km. Arrivo di pioggia su Giammoro non confermato."
            status = "watch"
            title = "Attività elettrica nei dintorni"
        elif nearby:
            candidates = [c for c in tracking.get("candidates", []) or [] if isinstance(c, dict)]
            motion = tracking.get("motion", {}) or {}
            single_moving_away = (
                len(candidates) == 1
                and motion.get("status") == "tracked"
                and motion.get("approaching") is False
            )
            phenomenon = "Piogge o temporali" if flashes30 is not None and flashes30 > 0 else "Aree di pioggia"
            text = (
                f"{phenomenon} sono presenti nei dintorni, ma la traiettoria osservata non è diretta verso Giammoro."
                if single_moving_away
                else f"{phenomenon} sono presenti nei dintorni. Al momento non è confermato un arrivo su Giammoro."
            )
            status = "watch"
            title = "Da monitorare"
        elif not radar_fresh:
            text = "I principali dati osservativi sono temporaneamente incompleti. La situazione resta da monitorare."
            status = "watch"
            title = "Da monitorare"
        else:
            if lightning_fresh and flashes30 is not None:
                text = "Al momento radar e fulmini non mostrano fenomeni rilevanti vicino a Giammoro."
            else:
                text = "Il radar non mostra fenomeni rilevanti vicino a Giammoro; i dati sui fulmini sono temporaneamente non disponibili."
            status = "calm"
            title = "Tranquillo"

    # Report partial coverage without modifying the operational status or thresholds.
    products = (data.get("dpc_observations") or {}).get("products") or {}
    missing = [key for key in ("SRI", "VMI")
               if isinstance(products.get(key), dict) and products[key].get("ok") is False]
    if radar_fresh and missing:
        indicators["radar_coverage"] = "Copertura parziale: " + ", ".join(missing) + " non disponibile"
        if status == "calm":
            title = "Nessun segnale nel radar disponibile"
            text = ("Nessun fenomeno rilevante segnalato dal radar disponibile; "
                    "la copertura radar è parziale e non consente una verifica completa.")
            if not lightning_fresh or flashes30 is None:
                text += " Dati sui fulmini non disponibili."

    return {
        "window": "0–3 h",
        "status": status,
        "title": title,
        "text": text,
        "detail": detail,
        "nearest_signal_km": round(nearest_radar, 1) if nearest_radar is not None and nearest_radar <= 30 else None,
        "indicators": indicators,
    }


def current_summary(data: dict, now: datetime) -> dict[str, Any]:
    """Usa il motore esistente ma non deduce cielo sereno quando la copertura manca."""
    out = base.current_summary(data, now)
    metrics = ((data.get("territory", {}) or {}).get("metrics", {}) or {})
    cloud = base.num((metrics.get("cloud_cover", {}) or {}).get("value"))
    if cloud is None and out.get("kind") == "calm":
        out.update({
            "icon": "◌",
            "kind": "cloudy",
            "label": "Condizioni del cielo temporaneamente non disponibili",
            "condition_available": False,
        })
    else:
        out["condition_available"] = True

    sky = _cloud_consensus(data, now)
    if sky is not None:
        out["sky_estimate"] = sky
        if out.get("kind") not in {"rain", "storm"}:
            out.update({
                "icon": sky["icon"],
                "kind": sky["kind"],
                "label": sky["label"],
                "condition_available": True,
            })
            out["description"] = "Stima modelli: " + sky["label"].lower()
        else:
            out["description"] = out.get("label") or "Situazione attuale"
    else:
        out["sky_estimate"] = {
            "status": "single_model" if cloud is not None else "unavailable",
            "source": "modello singolo" if cloud is not None else "dati di copertura nuvolosa assenti",
            "cloud_cover": cloud,
        }
        out["description"] = (
            "Stima modello: " + str(out.get("label") or "").lower()
            if cloud is not None and out.get("kind") not in {"rain", "storm"}
            else out.get("label") or "Situazione attuale"
        )
    return out


def build(data: dict, raw: dict | None, source_label: str, now: datetime) -> dict[str, Any]:
    current = current_summary(data, now)
    days = base.daily_forecast(raw or {}, now)
    for day in days:
        day["basis"] = source_label
    return {
        "generated_at": now.isoformat(timespec="seconds"),
        "source": source_label,
        "current": current,
        "hourly": base.hourly_forecast(raw or {}, now, limit=36),
        "days": days,
        "multi_model": base.multi_model_consensus(data),
        "forecast_available": bool(raw),
        "stale": False,
    }


def _future_hourly(rows: list[dict] | None, now: datetime) -> list[dict]:
    cutoff = now.replace(minute=0, second=0, microsecond=0)
    future: list[dict] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        dt = _local_dt(row.get("time"), now)
        if dt is None or dt < cutoff:
            continue
        item = copy.deepcopy(row)
        item["time"] = dt.isoformat(timespec="minutes")
        item["label_time"] = dt.strftime("%H:%M")
        future.append(item)
    future.sort(key=lambda row: row["time"])
    return future


def _daily_from_hourly(rows: list[dict], now: datetime, source_label: str) -> list[dict]:
    raw_hourly = {
        "time": [],
        "temperature_2m": [],
        "precipitation": [],
        "cloud_cover": [],
        "wind_speed_10m": [],
        "wind_gusts_10m": [],
        "weather_code": [],
    }
    for row in rows:
        raw_hourly["time"].append(row.get("time"))
        raw_hourly["temperature_2m"].append(row.get("temperature"))
        raw_hourly["precipitation"].append(row.get("precipitation"))
        raw_hourly["cloud_cover"].append(row.get("cloud_cover"))
        raw_hourly["wind_speed_10m"].append(row.get("wind_kmh"))
        raw_hourly["wind_gusts_10m"].append(row.get("gust_kmh"))
        raw_hourly["weather_code"].append(row.get("weather_code"))
    days = base.daily_forecast({"hourly": raw_hourly}, now)
    for day in days:
        day["basis"] = source_label
    return days


def _fallback_home(previous: dict | None, data: dict, now: datetime) -> dict | None:
    old = copy.deepcopy((previous or {}).get("home_summary") or {})
    if not old.get("forecast_available"):
        return None
    generated = _local_dt(old.get("generated_at"), now)
    if not generated:
        return None
    try:
        age = max(0, int((now - generated).total_seconds() / 60))
    except TypeError:
        return None
    if age > STALE_MAX_MINUTES:
        return None

    old["current"] = current_summary(data, now)
    old["stale"] = True
    old["stale_age_minutes"] = age
    old["served_at"] = now.isoformat(timespec="seconds")

    future = _future_hourly(old.get("hourly"), now)
    old["hourly"] = future
    old["days"] = _daily_from_hourly(future, now, old.get("source") or "modello precedente")
    if future:
        old["forecast_available"] = True
        old["stale_reason"] = "fonte modellistica temporaneamente non disponibile"
    else:
        old["forecast_available"] = False
        old["stale_reason"] = "previsione precedente esaurita; fonte modellistica temporaneamente non disponibile"
    return old


def apply(data: dict, collector, previous: dict | None = None) -> dict:
    now = collector.now_local()
    raw = None
    source = "ItaliaMeteo ICON-2I"
    error = None
    try:
        label, model_id, days = collector.MODEL_SPECS[0]
        source = label
        raw = collector.fetch_json(collector.OPEN_METEO, collector.model_params(model_id, max(3, days)))
    except Exception as exc:
        error = exc
        meta = data.setdefault("meta", {})
        meta.setdefault("collector_errors", []).append(f"home-forecast: {exc}")
        if meta.get("collector_status") != "offline":
            meta["collector_status"] = "degraded"

    if raw:
        data["home_summary"] = build(data, raw, source, now)
    else:
        fallback = _fallback_home(previous, data, now)
        data["home_summary"] = fallback or build(data, None, source, now)
        if error and fallback:
            data["home_summary"]["fallback_error"] = str(error)

    # Il riepilogo 0–3 h della home viene sempre ricostruito dai dati correnti,
    # anche quando la previsione oraria usa temporaneamente un fallback precedente.
    data["home_summary"]["nowcast_simple"] = simple_nowcast(data)

    # Il 3–48 h descrive una tendenza, non un rischio operativo: separa
    # probabilità di pioggia, incertezza quantitativa e impatto modellistico.
    model_outlook.apply(data)
    return data
