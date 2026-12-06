"""Five tools: truthful model data, marine availability and static-page integration."""
import json
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo

import tools_dashboard_data as mod
import site_prepare


NOW = datetime(2026, 12, 5, 19, 30, tzinfo=ZoneInfo("Europe/Rome"))


class FakeResponse:
    def __init__(self, value):
        self.value = value

    def raise_for_status(self):
        return None

    def json(self):
        return self.value


def marine_payload():
    return {
        "latitude": 38.24,
        "longitude": 15.30,
        "hourly": {
            "time": ["2026-12-05T19:00", "2026-12-05T20:00", "2026-12-05T21:00"],
            "wave_height": [0.6, 0.8, None],
            "wave_direction": [240, 235, None],
            "wave_period": [4.1, 4.5, None],
            "sea_surface_temperature": [17.5, 17.4, None],
        },
    }


def test_marine_success_is_modelled_not_an_observation():
    def fetch(url, params, timeout):
        assert url == mod.MARINE_URL
        assert params["cell_selection"] == "sea"
        assert timeout <= 20
        return FakeResponse(marine_payload())

    result = mod.marine({}, NOW, fetch=fetch)
    assert result["status"] == "ok"
    assert result["hours"][0]["wave_height"] == 0.6
    assert result["model_grid_point"]["latitude"] == 38.24
    assert "non misurazione di boa" in result["note"]
    assert len(result["hours"]) == 2


def test_marine_reuses_recent_data_without_request():
    old = {"status": "ok", "retrieved_at": (NOW-timedelta(minutes=40)).isoformat(), "hours": [{"wave_height": 1.2}]}
    result = mod.marine(old, NOW, fetch=lambda *a, **k: (_ for _ in ()).throw(AssertionError("Must not refetch")))
    assert result == old


def test_marine_failure_marks_previous_forecast_stale_not_current():
    old = {"status": "ok", "retrieved_at": (NOW-timedelta(hours=4)).isoformat(),
           "hours": [{"wave_height": 0.5}]}
    def failed(*args, **kwargs):
        raise mod.requests.Timeout("temporarily unreachable")
    result = mod.marine(old, NOW, fetch=failed)
    assert result["status"] == "stale"
    assert result["stale_age_minutes"] == 240
    assert result["hours"] == old["hours"]
    assert result["error_class"] == "Timeout"


def test_marine_failure_never_creates_false_zero():
    def failed(*args, **kwargs):
        raise mod.requests.ConnectionError("unreachable")
    result = mod.marine({}, NOW, fetch=failed)
    assert result["status"] == "unavailable"
    assert result["hours"] == []
    assert result["retrieved_at"] is None
    assert "wave_height" not in result


def test_meteogram_does_not_invent_missing_values():
    fake_rows = [{"time": NOW.isoformat(), "temperature": 16.2, "precipitation": None,
                  "wind_kmh": 7.1, "gust_kmh": 14.2, "cloud_cover": 30}]
    with patch.object(mod.home_forecast, "hourly_forecast", return_value=fake_rows), patch.object(
        mod.home_hourly_consensus, "consensus_hourly", return_value=(fake_rows, ["ICON-2I"])
    ):
        result = mod.meteogram({"home_summary": {}}, {"italia_meteo_arpae_icon_2i": {"hourly": {}}}, NOW)
    assert result["available"]
    assert result["hours"][0]["precipitation"] is None
    assert "ICON-2I" in result["models"]
    assert result["models"]["ICON-2I"][0]["temperature"] == 16.2


def test_five_tools_are_in_build_with_archive_and_view_restoration():
    site = site_prepare.transform(Path("index.html").read_text(encoding="utf-8"))
    script = Path("tools_ui.js").read_text(encoding="utf-8")
    workflow = Path(".github/workflows/update-weather.yml").read_text(encoding="utf-8")
    refresh = Path("auto_refresh_ui.js").read_text(encoding="utf-8")
    assert "toolsStyles" in site
    assert "toolsBtn" in site
    assert 'Meteo mare' in script
    assert 'Qualità dell\'aria' not in script
    assert 'station_rain_history.json ais_history.json .nojekyll _site/' in workflow
    assert 'python tools_dashboard_data.py' in workflow
    assert '"tools_ui.js"' in workflow
    assert "getElementById('toolsBtn')?.click()" in refresh
    assert 'id="themeToggle"' in site
