"""Regressions for wind bearing, circular consensus and optional marine values."""
from datetime import datetime
from zoneinfo import ZoneInfo
from unittest.mock import patch

import tools_dashboard_data as mod


NOW = datetime(2026, 12, 5, 20, 0, tzinfo=ZoneInfo("Europe/Rome"))


def test_circular_direction_wraps_north():
    values = [
        {"wind_kmh": 13, "wind_direction": 350},
        {"wind_kmh": 11, "wind_direction": 10},
        {"wind_kmh": 9, "wind_direction": None},
    ]
    assert mod.wind_consensus_direction(values) == 0.0


def test_direction_withheld_on_disagreement_or_one_model():
    assert mod.wind_consensus_direction([
        {"wind_kmh": 7, "wind_direction": 90},
        {"wind_kmh": 7, "wind_direction": 270},
    ]) is None
    assert mod.wind_consensus_direction([{"wind_kmh": 7, "wind_direction": 30}]) is None
    assert mod.wind_consensus_direction([
        {"wind_kmh": 1, "wind_direction": 45},
        {"wind_kmh": 3, "wind_direction": None},
    ]) is None


def test_direction_is_missing_when_invalid():
    assert mod.wind_bearing(None) is None
    assert mod.wind_bearing("foo") is None
    assert mod.wind_bearing(-1) is None
    assert mod.wind_bearing(361) is None
    assert mod.wind_bearing(360) == 0


def test_model_directions_use_exact_hour_and_timezone():
    raw = {"hourly": {
        "time": ["2026-12-05T20:00", "2026-12-05T21:00"],
        "wind_direction_10m": [359, None],
    }}
    directions = mod.model_directions(raw)
    assert directions["2026-12-05T20:00+01:00"] == 359
    assert directions["2026-12-05T21:00+01:00"] is None


def test_meteogram_does_not_invent_direction():
    rows = [{"time": NOW.isoformat(timespec="minutes"), "temperature": 14,
             "wind_kmh": 11, "gust_kmh": 20}]
    raw = {"hourly": {"time": ["2026-12-05T20:00"], "wind_direction_10m": [180]}}
    cache = {"italia_meteo_arpae_icon_2i": raw}
    with patch.object(mod.home_forecast, "hourly_forecast", return_value=rows), patch.object(
        mod.home_hourly_consensus, "consensus_hourly", return_value=(rows, ["ICON-2I"])
    ):
        result = mod.meteogram({}, cache, NOW)
    assert result["models"]["ICON-2I"][0]["wind_direction"] == 180
    assert result["hours"][0]["wind_direction"] is None
    assert result["hours"][0]["wind_min"] == 11
    assert result["hours"][0]["gust_max"] == 20


def test_marine_optional_parameters_are_null_when_missing():
    raw = {
        "hourly": {
            "time": ["2026-12-05T20:00", "2026-12-05T21:00"],
            "wave_height": [0.7, 0.8],
        }
    }
    rows = mod._marine_rows(raw, NOW)
    assert len(rows) == 2
    assert rows[0]["swell_wave_height"] is None
    assert rows[0]["ocean_current_velocity"] is None


def test_extended_marine_api_parameter_selection():
    class Response:
        def raise_for_status(self): return None
        def json(self):
            return {"latitude": 38.24, "longitude": 15.30,
                    "hourly": {"time": ["2026-12-05T20:00"],
                               "wave_height": [0.8], "swell_wave_height": [0.4],
                               "ocean_current_velocity": [0.7]}}
    def fetch(url, params, timeout):
        assert "swell_wave_height" in params["hourly"]
        assert "ocean_current_velocity" in params["hourly"]
        assert params["forecast_days"] == 4
        return Response()
    result = mod.marine({}, NOW, fetch=fetch)
    assert result["status"] == "ok"
    assert result["hours"][0]["ocean_current_velocity"] == 0.7
    assert result["hours"][0]["swell_wave_height"] == 0.4
