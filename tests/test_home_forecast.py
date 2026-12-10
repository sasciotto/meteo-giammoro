from datetime import datetime
from zoneinfo import ZoneInfo

import home_forecast as h

TZ = ZoneInfo("Europe/Rome")


def raw_fixture():
    return {
        "hourly": {
            "time": [
                "2026-10-10T22:00", "2026-10-10T23:00",
                "2026-10-11T00:00", "2026-10-11T01:00", "2026-10-11T12:00"
            ],
            "temperature_2m": [17, 16.5, 16, 15.5, 22],
            "precipitation": [0, 0.2, 1.2, 0.5, 0],
            "cloud_cover": [70, 90, 95, 90, 30],
            "wind_speed_10m": [8, 10, 12, 10, 15],
            "wind_gusts_10m": [15, 18, 25, 20, 30],
            "weather_code": [2, 61, 63, 61, 1],
        }
    }


def base_data():
    return {
        "nowcast": {"level": "moderato"},
        "territory": {"metrics": {"rain_1h": {"value": 0}, "cloud_cover": {"value": 60}}},
        "nowcast_tracking": {
            "status": "detected", "age_minutes": 5,
            "product": "SRI",
            "hazard_cell": {"distance_km": 12, "peak_value": 8},
            "cell": {"distance_km": 30, "peak_value": 20},
            "motion": {"status": "tracked", "eta_minutes": None},
        },
        "lightning": {"status": "ok", "radii": {"20": {"flash_count": 0}}},
    }


def test_nearby_radar_cell_stays_in_nowcast_without_replacing_current_sky():
    out = h.current_summary(base_data(), datetime(2026, 10, 10, 22, 30, tzinfo=TZ))
    assert out["kind"] == "cloudy"
    assert out["short_term"]["title"] == "Fenomeni molto vicini"
    assert out["storm"]["title"] == "Pioggia nelle vicinanze"


def test_hourly_forecast_returns_future_hours():
    out = h.hourly_forecast(raw_fixture(), datetime(2026, 10, 10, 22, 30, tzinfo=TZ), limit=3)
    assert len(out) == 3
    assert out[0]["label_time"] == "22:00"
    assert out[1]["kind"] == "rain"


def test_daily_forecast_separates_today_and_tomorrow():
    out = h.daily_forecast(raw_fixture(), datetime(2026, 10, 10, 22, 30, tzinfo=TZ))
    assert [x["key"] for x in out] == ["today", "tomorrow"]
    assert out[0]["precipitation_sum"] == 0.2
    assert out[1]["precipitation_sum"] == 1.7


def test_multi_model_consensus_exposes_range_and_wet_models():
    data = {
        "model_details": [
            {"label": "ICON-2I", "ok": True, "next_3_48h": {"precip_sum": 0.0, "gust_max": 30}},
            {"label": "ICON", "ok": True, "next_3_48h": {"precip_sum": 1.2, "gust_max": 31}},
            {"label": "ECMWF", "ok": True, "next_3_48h": {"precip_sum": 8.0, "gust_max": 35}},
            {"label": "GFS", "ok": True, "next_3_48h": {"precip_sum": 3.0, "gust_max": 32}},
        ]
    }
    out = h.multi_model_consensus(data)
    assert out["available"] is True
    assert out["models_count"] == 4
    assert out["wet_models"] == 3
    assert out["precip_min_mm"] == 0.0
    assert out["precip_max_mm"] == 8.0
    assert out["agreement"] == "basso"


def test_missing_lightning_data_is_not_zero_or_absence():
    current = base_data()
    current["lightning"] = {"status": "unavailable"}
    current["nowcast_tracking"] = {"status": "no_data"}
    current["territory"]["metrics"]["rain_1h"]["value"] = None
    assert h._lightning_count(current, 20) is None
    summary = h.current_summary(current, datetime(2026, 10, 10, 22, 30, tzinfo=TZ))
    assert summary["storm"]["title"] == "Temporali: osservazioni insufficienti"
    assert "non verificabili" in summary["storm"]["text"]
    assert "Non risultano fulmini" not in summary["storm"]["text"]


def test_verified_lightning_zero_can_be_called_zero_only_with_fresh_age():
    data = base_data()
    data["lightning"]["age_minutes"] = 5
    data["nowcast_tracking"] = {"status": "no_cell", "age_minutes": 5}
    assert h._lightning_count(data, 20) == 0
    result = h.current_summary(data, datetime(2026, 10, 10, 22, 30, tzinfo=TZ))
    assert "Nessun fulmine entro 20 km" in result["storm"]["text"]
    data["lightning"]["age_minutes"] = 90
    assert h._lightning_count(data, 20) is None


def test_lightning_unavailable_does_not_suppress_valid_nearby_radar_cell():
    data = base_data()
    data["lightning"] = {"status": "unavailable"}
    current = h.current_summary(data, datetime(2026, 10, 10, 22, 30, tzinfo=TZ))
    assert current["storm"]["title"] == "Pioggia nelle vicinanze"
    assert "Fulminazioni non verificabili" in current["storm"]["text"]


def test_stale_radar_hazard_cannot_describe_current_local_rain():
    data = base_data()
    data["nowcast_tracking"]["age_minutes"] = 95
    out = h.current_summary(data, datetime(2026, 10, 10, 22, 30, tzinfo=TZ))
    assert "Fenomeni molto vicini" != out["short_term"]["title"]
    assert out["storm"]["title"] != "Pioggia nelle vicinanze"


def test_unconfirmed_two_frame_eta_cannot_claim_local_arrival():
    data = base_data()
    data["nowcast_tracking"]["motion"].update({
        "approaching": True, "frames": 2, "eta_minutes": 25,
        "closest_approach_km": 2,
    })
    data["nowcast_tracking"]["track_quality"] = {"status": "degraded"}
    out = h.current_summary(data, datetime(2026, 10, 10, 22, 30, tzinfo=TZ))
    assert out["short_term"]["title"] != "Possibile arrivo di pioggia"
    assert out["storm"]["title"] != "Cella tracciata in avvicinamento"


def test_confirmed_trajectory_with_local_passage_can_expose_eta():
    data = base_data()
    data["nowcast_tracking"]["motion"].update({
        "approaching": True, "frames": 3, "eta_minutes": 25,
        "closest_approach_km": 4,
    })
    data["nowcast_tracking"]["track_quality"] = {"status": "good"}
    out = h.current_summary(data, datetime(2026, 10, 10, 22, 30, tzinfo=TZ))
    assert out["short_term"]["title"] == "Possibile arrivo di pioggia"
    assert out["storm"]["title"] == "Cella tracciata in avvicinamento"


def test_good_track_with_distant_closest_approach_is_not_local_eta():
    data = base_data()
    data["nowcast_tracking"]["motion"].update({
        "approaching": True, "frames": 3, "eta_minutes": 25,
        "closest_approach_km": 22,
    })
    data["nowcast_tracking"]["track_quality"] = {"status": "good"}
    out = h.current_summary(data, datetime(2026, 10, 10, 22, 30, tzinfo=TZ))
    assert out["short_term"]["title"] != "Possibile arrivo di pioggia"
