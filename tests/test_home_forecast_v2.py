from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import home_forecast_v2 as h

TZ = ZoneInfo("Europe/Rome")


def base_data():
    return {
        "meta": {"collector_status": "ok", "collector_errors": []},
        "territory": {"metrics": {}},
        "nowcast": {"level": "low"},
        "nowcast_tracking": {"status": "no_cell", "age_minutes": 5, "motion": {"status": "unavailable"}},
        "lightning": {
            "status": "ok",
            "age_minutes": 5,
            "radii": {"20": {"flash_count": 0}, "30": {"flash_count": 0}},
        },
        "model_details": [],
    }


def hour(ts, temp=18, rain=0.0, cloud=50, wind=5, gust=10, code=2):
    return {
        "time": ts,
        "label_time": "vecchio",
        "temperature": temp,
        "precipitation": rain,
        "cloud_cover": cloud,
        "wind_kmh": wind,
        "gust_kmh": gust,
        "weather_code": code,
    }


def test_current_summary_does_not_invent_clear_sky_without_cloud_data():
    out = h.current_summary(base_data(), datetime(2026, 10, 18, 1, 0, tzinfo=TZ))
    assert out["condition_available"] is False
    assert "non disponibili" in out["label"].lower()


def test_apply_reuses_recent_previous_forecast_and_marks_degraded():
    now = datetime(2026, 10, 18, 1, 0, tzinfo=TZ)

    class Collector:
        MODEL_SPECS = [("ItaliaMeteo ICON-2I", "icon", 3)]
        OPEN_METEO = "https://example.invalid"
        @staticmethod
        def now_local(): return now
        @staticmethod
        def model_params(model_id, days): return {"models": model_id}
        @staticmethod
        def fetch_json(*args, **kwargs): raise TimeoutError("timeout")

    previous = {
        "home_summary": {
            "generated_at": (now - timedelta(minutes=25)).isoformat(),
            "source": "ItaliaMeteo ICON-2I",
            "forecast_available": True,
            "hourly": [hour(now.replace(minute=0).isoformat())],
            "days": [{"key": "today"}],
            "multi_model": {"available": True},
            "current": {"label": "vecchio"},
        }
    }
    out = h.apply(base_data(), Collector, previous=previous)
    assert out["meta"]["collector_status"] == "degraded"
    assert out["home_summary"]["forecast_available"] is True
    assert out["home_summary"]["stale"] is True
    assert out["home_summary"]["stale_age_minutes"] == 25
    assert out["home_summary"]["current"]["condition_available"] is False
    assert out["home_summary"]["hourly"][0]["label_time"] == "01:00"
    assert out["home_summary"]["nowcast_simple"]["title"] == "Tranquillo"


def test_fallback_filters_elapsed_hours_and_relabels_across_midnight():
    now = datetime(2026, 10, 19, 0, 20, tzinfo=TZ)
    previous = {
        "home_summary": {
            "generated_at": datetime(2026, 10, 18, 23, 50, tzinfo=TZ).isoformat(),
            "source": "ItaliaMeteo ICON-2I",
            "forecast_available": True,
            "hourly": [
                hour("2026-10-18T23:00:00+02:00"),
                hour("2026-10-19T00:00:00+02:00"),
                hour("2026-10-19T01:00:00+02:00", cloud=80, code=3),
                hour("2026-10-20T00:00:00+02:00", rain=1.0, cloud=90, code=61),
            ],
            "days": [{"key": "today", "label": "Oggi vecchio"}, {"key": "tomorrow", "label": "Domani vecchio"}],
        }
    }
    out = h._fallback_home(previous, base_data(), now)
    assert [row["time"][:13] for row in out["hourly"]] == [
        "2026-10-19T00", "2026-10-19T01", "2026-10-20T00"
    ]
    assert [day["key"] for day in out["days"]] == ["today", "tomorrow"]
    assert [day["label"] for day in out["days"]] == ["Oggi", "Domani"]
    assert all(day["basis"] == "ItaliaMeteo ICON-2I" for day in out["days"])


def test_fallback_marks_forecast_unavailable_when_future_horizon_is_exhausted():
    now = datetime(2026, 10, 19, 10, 15, tzinfo=TZ)
    previous = {
        "home_summary": {
            "generated_at": datetime(2026, 10, 19, 9, 50, tzinfo=TZ).isoformat(),
            "source": "ItaliaMeteo ICON-2I",
            "forecast_available": True,
            "hourly": [
                hour("2026-10-19T08:00:00+02:00"),
                hour("2026-10-19T09:00:00+02:00"),
            ],
            "days": [{"key": "today", "label": "Oggi"}],
        }
    }
    out = h._fallback_home(previous, base_data(), now)
    assert out["forecast_available"] is False
    assert out["hourly"] == []
    assert out["days"] == []
    assert "esaurita" in out["stale_reason"]


def test_build_keeps_extended_hourly_horizon_for_safe_fallback():
    now = datetime(2026, 10, 19, 10, 8, tzinfo=TZ)
    times = [(now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=i)).isoformat() for i in range(48)]
    raw = {"hourly": {
        "time": times,
        "temperature_2m": [18] * 48,
        "precipitation": [0] * 48,
        "cloud_cover": [50] * 48,
        "wind_speed_10m": [5] * 48,
        "wind_gusts_10m": [10] * 48,
        "weather_code": [2] * 48,
    }}
    out = h.build(base_data(), raw, "ItaliaMeteo ICON-2I", now)
    assert len(out["hourly"]) == 36


def test_simple_nowcast_is_calm_when_radar_and_lightning_are_quiet():
    data = base_data()
    data["territory"]["metrics"]["rain_1h"] = {"value": 0.0}
    out = h.simple_nowcast(data)
    assert out["status"] == "calm"
    assert out["title"] == "Tranquillo"
    assert "non mostrano fenomeni rilevanti" in out["text"]
    assert out["indicators"] == {
        "radar": "Nessun nucleo rilevante",
        "trajectory": "Non applicabile",
        "lightning": "Assenti entro 30 km",
        "distance": None,
    }


def test_simple_nowcast_uses_nearest_radar_candidate_for_watch_state():
    data = base_data()
    data["nowcast"] = {"level": "moderato"}
    data["territory"]["metrics"]["rain_1h"] = {"value": 0.0}
    data["nowcast_tracking"] = {
        "status": "detected",
        "age_minutes": 8,
        "candidates": [
            {"distance_km": 41.6},
            {"distance_km": 24.1},
        ],
        "motion": {"status": "tracked", "approaching": False},
    }
    out = h.simple_nowcast(data)
    assert out["status"] == "watch"
    assert out["title"] == "Da monitorare"
    assert out["nearest_signal_km"] == 24.1
    assert out["indicators"]["radar"] == "Piogge nei dintorni"
    assert out["indicators"]["trajectory"] == "Nessun arrivo confermato"
    assert out["indicators"]["lightning"] == "Assenti entro 30 km"
    assert out["indicators"]["distance"] == "~24 km"
    assert "non è confermato un arrivo" in out["text"]


def test_simple_nowcast_marks_single_cell_moving_away_as_non_direct():
    data = base_data()
    data["nowcast"] = {"level": "moderato"}
    data["territory"]["metrics"]["rain_1h"] = {"value": 0.0}
    data["nowcast_tracking"] = {
        "status": "detected",
        "age_minutes": 5,
        "candidates": [{"distance_km": 22.0}],
        "motion": {"status": "tracked", "approaching": False},
    }
    out = h.simple_nowcast(data)
    assert out["status"] == "watch"
    assert out["indicators"]["trajectory"] == "Non diretta verso Giammoro"
    assert "non è diretta verso Giammoro" in out["text"]


def test_simple_nowcast_marks_reliable_local_approach_as_incoming():
    data = base_data()
    data["territory"]["metrics"]["rain_1h"] = {"value": 0.0}
    data["nowcast_tracking"] = {
        "status": "detected",
        "age_minutes": 6,
        "candidates": [{"distance_km": 28.0}],
        "motion": {
            "status": "tracked",
            "frames": 4,
            "approaching": True,
            "closest_approach_km": 7.0,
            "closest_approach_minutes": 95,
            "eta_minutes": None,
        },
        "track_quality": {"status": "good"},
    }
    data["trajectory_reliability"] = {"score": 88, "status": "good"}
    out = h.simple_nowcast(data)
    assert out["status"] == "incoming"
    assert out["title"] == "Possibili fenomeni in arrivo"
    assert "prossime 3 ore" in out["text"]
    assert out["indicators"]["radar"] == "Piogge nei dintorni"
    assert out["indicators"]["trajectory"] == "Possibile arrivo"
    assert out["indicators"]["distance"] == "~28 km"


def test_simple_nowcast_marks_lightning_within_20km_as_active():
    data = base_data()
    data["territory"]["metrics"]["rain_1h"] = {"value": 0.0}
    data["lightning"]["radii"]["20"]["flash_count"] = 3
    data["lightning"]["radii"]["30"]["flash_count"] = 4
    out = h.simple_nowcast(data)
    assert out["status"] == "active"
    assert out["title"] == "Fenomeni vicini o in corso"
    assert out["indicators"]["lightning"] == "Presenti entro 20 km"



def test_broad_instability_does_not_invent_nearby_rain_when_sri_has_no_echoes():
    data = base_data()
    data["nowcast"] = {"level": "moderato", "note": "Instabilità modellistica"}
    data["nowcast_tracking"].update({
        "product": "SRI", "peak_value": 0.0, "threshold": 2.0,
        "candidates": [], "sri_weak_echoes": [],
    })
    data["territory"]["metrics"]["rain_1h"] = {"value": 0.0}
    out = h.simple_nowcast(data)
    assert out["status"] == "calm"
    assert out["indicators"]["radar"] == "Nessun nucleo rilevante"
    assert "Aree di pioggia sono presenti" not in out["text"]


def test_weak_sri_echo_nearby_is_not_presented_as_confirmed_nucleus():
    data = base_data()
    data["nowcast"] = {"level": "moderato"}
    data["nowcast_tracking"].update({
        "product": "SRI", "peak_value": 1.1, "threshold": 2.0,
        "candidates": [], "sri_weak_echoes": [
            {"distance_km": 22.0, "peak_value": 0.9, "pixels": 6}
        ],
    })
    data["territory"]["metrics"]["rain_1h"] = {"value": 0.0}
    out = h.simple_nowcast(data)
    assert out["status"] == "watch"
    assert out["title"] == "Echi deboli da monitorare"
    assert out["indicators"]["radar"] == "Echi deboli non tracciabili"
    assert "nessun nucleo tracciabile" in out["text"]
    assert out["indicators"]["trajectory"] == "Non applicabile"


def test_satellite_clouds_alone_do_not_create_tracking_or_rain_signal():
    data = base_data()
    data["nowcast"] = {"level": "moderato"}
    data["nowcast_evidence"] = {
        "satellite": "Nuvolosità alta sopra lo Stretto di Messina"
    }
    data["territory"]["metrics"]["rain_1h"] = {"value": 0.0}
    out = h.simple_nowcast(data)
    assert out["status"] == "calm"
    assert "pioggia sono presenti" not in out["text"].lower()


def test_cloud_consensus_is_model_estimate_with_explicit_disagreement():
    now = datetime(2026, 12, 10, 16, 12, tzinfo=TZ)
    data = base_data()
    data["territory"]["metrics"]["cloud_cover"] = {"value": 56}
    data["model_details"] = [
        {"ok": True, "label": label,
         "current": {"time": "2026-12-10T16:00", "cloud_cover": value}}
        for label, value in (("ICON-2I", 56), ("DWD", 86), ("ECMWF", 44), ("GFS", 32))
    ]
    out = h.current_summary(data, now)
    assert out["sky_estimate"]["model_count"] == 4
    assert out["sky_estimate"]["cloud_cover"] == 50.0
    assert out["sky_estimate"]["spread"] == 54.0
    assert out["sky_estimate"]["disagreement"] is True
    assert out["label"] == "Cielo variabile"
    assert out["description"].startswith("Stima modelli:")


def test_cloud_consensus_rejects_stale_and_missing_model_times():
    now = datetime(2026, 12, 10, 16, 12, tzinfo=TZ)
    data = base_data()
    data["model_details"] = [
        {"ok": True, "current": {"time": "2026-12-10T10:00", "cloud_cover": 100}},
        {"ok": True, "current": {"cloud_cover": 0}},
    ]
    out = h.current_summary(data, now)
    assert out["sky_estimate"]["status"] == "unavailable"
    assert out["condition_available"] is False


def test_cloud_consensus_does_not_override_observed_nearby_radar_rain():
    now = datetime(2026, 12, 10, 16, 12, tzinfo=TZ)
    data = base_data()
    data["territory"]["metrics"]["cloud_cover"] = {"value": 40}
    data["territory"]["metrics"]["rain_1h"] = {"value": 0.5}
    data["model_details"] = [
        {"ok": True, "current": {"time": "2026-12-10T16:00", "cloud_cover": 5}},
        {"ok": True, "current": {"time": "2026-12-10T16:00", "cloud_cover": 10}},
    ]
    out = h.current_summary(data, now)
    assert out["kind"] == "rain"
    assert out["sky_estimate"]["status"] == "model_consensus"


def test_weak_echo_closer_than_structured_cell_remains_visible():
    data = base_data()
    data["territory"]["metrics"]["rain_1h"] = {"value": 0}
    data["nowcast_tracking"] = {
        "status": "detected", "age_minutes": 5,
        "candidates": [{"distance_km": 21}],
        "sri_weak_echoes": [{"distance_km": 5.9, "peak_value": 1.94}],
        "motion": {"status": "tracked", "approaching": True,
                   "closest_approach_km": 21.7, "frames": 2},
        "track_quality": {"status": "degraded"},
    }
    out = h.simple_nowcast(data)
    assert out["status"] == "watch"
    assert "5 km" in out["detail"] or "6 km" in out["detail"]
    assert out["indicators"]["trajectory"] == "Nessun arrivo confermato"


def test_nearby_hazard_cell_never_overrides_model_cloud_consensus():
    now = datetime(2026, 12, 10, 16, 40, tzinfo=TZ)
    data = base_data()
    data["territory"]["metrics"] = {
        "rain_1h": {"value": 0.04}, "cloud_cover": {"value": 60}
    }
    data["nowcast_tracking"] = {
        "status": "detected", "age_minutes": 5, "product": "SRI",
        "hazard_cell": {"distance_km": 6.4, "peak_value": 3.2},
        "cell": {"distance_km": 6.4, "peak_value": 3.2},
        "motion": {"status": "tracked", "frames": 2, "eta_minutes": None},
    }
    data["model_details"] = [
        {"ok": True, "label": label,
         "current": {"time": "2026-12-10T16:30", "cloud_cover": cover}}
        for label, cover in (("ICON-2I", 58), ("DWD", 90), ("ECMWF", 49), ("GFS", 51))
    ]
    out = h.current_summary(data, now)
    assert out["kind"] == "cloudy"
    assert out["label"] == "Cielo variabile"
    assert out["description"] == "Stima modelli: cielo variabile"
    assert out["short_term"]["title"] == "Fenomeni molto vicini"
    assert out["storm"]["title"] == "Pioggia nelle vicinanze"


def test_high_trajectory_score_cannot_bypass_two_scans():
    data = base_data()
    data["nowcast_tracking"] = {
        "status": "detected", "age_minutes": 5,
        "candidates": [{"distance_km": 27}],
        "motion": {
            "status": "tracked", "approaching": True,
            "frames": 2, "eta_minutes": 42, "closest_approach_km": 3,
        },
        "track_quality": {"status": "degraded"},
    }
    data["trajectory_reliability"] = {"score": 96, "status": "good"}
    assert h._trajectory_reliable(data) is False
    assert h.simple_nowcast(data)["status"] != "incoming"


def test_good_trajectory_to_distant_area_is_not_local_arrival():
    data = base_data()
    data["nowcast_tracking"] = {
        "status": "detected", "age_minutes": 5,
        "candidates": [{"distance_km": 29}],
        "motion": {
            "status": "tracked", "approaching": True,
            "frames": 3, "eta_minutes": 42,
            "closest_approach_km": 22.0,
            "closest_approach_minutes": 42,
        },
        "track_quality": {"status": "good"},
    }
    data["trajectory_reliability"] = {"score": 96, "status": "good"}
    assert h._trajectory_reliable(data) is True
    assert h._incoming_within_three_hours(data) is False


def test_stale_tracking_cannot_be_confirmed_despite_good_score():
    data = base_data()
    data["nowcast_tracking"] = {
        "status": "detected", "age_minutes": 38,
        "candidates": [{"distance_km": 25}],
        "motion": {
            "status": "tracked", "approaching": True,
            "frames": 3, "eta_minutes": 28, "closest_approach_km": 3,
        },
        "track_quality": {"status": "good"},
    }
    data["trajectory_reliability"] = {"score": 92}
    assert h.simple_nowcast(data)["status"] != "incoming"


def test_secondary_cell_distant_closest_passage_is_not_local_arrival():
    data = base_data()
    data["nowcast_tracking"] = {
        "status": "detected", "age_minutes": 5,
        "candidates": [{"distance_km": 27}],
        "motion": {"status": "unavailable"},
    }
    data["approaching_cells"] = {
        "status": "confirmed", "count": 1,
        "cells": [{
            "confidence": "high", "eta_minutes": 35,
            "closest_approach_km": 23, "closest_approach_minutes": 35,
        }],
    }
    assert h._incoming_within_three_hours(data) is False
    assert h.simple_nowcast(data)["status"] != "incoming"


def test_partial_radar_coverage_is_visible_without_changing_prediction():
    data = base_data()
    data["dpc_observations"] = {"products": {"SRI": {"ok": True}, "VMI": {"ok": False}}}
    out = h.simple_nowcast(data)
    assert out["status"] == "calm"
    assert "radar disponibile" in out["title"]
    assert "copertura radar è parziale" in out["text"]
    assert "VMI" in out["indicators"]["radar_coverage"]
