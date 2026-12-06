"""Gualtieri Sicaminò: real DRPC identity, correct CMS data and safe freshness.

No synthetic or different-town data are used as fallback observations.
"""
from datetime import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import collector
import station_policy

CMS_REAL_NAME = "Gualtieri Sicamino' (DRPC) CAE CAETech"
GROUP_NAME = "Gualtieri Sicaminò"
TZ = ZoneInfo("Europe/Rome")


def source_table(name=CMS_REAL_NAME, time="15:30", network="Protezione Civile"):
    """Fixture follows the actual CMS schema, including the dewpoint column."""
    return f"""
    <table><thead><tr>
      <th>Nome Stazione</th><th>Pr</th><th>Quota</th><th>Temp</th>
      <th>Max</th><th>Min</th><th>Umidità</th><th>Rugiada</th>
      <th>Vento</th><th>Raffica</th><th>Dir</th>
      <th>Pioggia</th><th>Mese</th><th>Pressione</th>
      <th>Ora</th><th>Rete</th>
    </tr></thead><tbody><tr>
      <td>{name}</td><td>ME</td><td>175</td><td>12.5</td>
      <td>16.7</td><td>10.4</td><td>74</td><td>8.0</td>
      <td>-</td><td>-</td><td>-</td>
      <td>0.0</td><td>6.2</td><td>-</td>
      <td>{time}</td><td>{network}</td>
    </tr></tbody></table>
    """


def real_config_group():
    config = json.loads(Path("config/stations.json").read_text(encoding="utf-8"))
    matches = [group for group in config["station_groups"]
               if group["label"] == GROUP_NAME]
    assert len(matches) == 1
    return matches[0]


def test_gualtieri_configured_as_distinct_official_station_not_substitute():
    group=real_config_group()
    assert group["candidates"] == ["Gualtieri Sicaminò (DRPC)"]
    assert group["allow_substitute"] is False
    assert group["substitutes"] == []
    assert "Gualtieri Sicaminò" not in collector.CONFIG.get("additional_support", [])
    assert station_policy.effective_config(collector.CONFIG)["station_groups"][
        [g["label"] for g in collector.CONFIG["station_groups"]].index(GROUP_NAME)
    ]["candidates"] == group["candidates"]


def test_cms_parse_matches_real_station_including_instrument_suffix():
    rows=collector.parse_cms_table(source_table())
    station=collector._match_cms_station(rows, "Gualtieri Sicaminò (DRPC)")
    assert station is not None
    assert station["name"] == CMS_REAL_NAME
    assert station["province"] == "ME"
    assert station["altitude_m"] == 175
    assert station["temperature"] == 12.5
    assert station["tmax"] == 16.7
    assert station["tmin"] == 10.4
    assert station["humidity"] == 74
    assert station["rain_day"] == 0
    assert station["rain_month"] == 6.2
    assert station["wind"] is None  # The 8.0 source column is Rugiada, not wind.
    assert station["gust"] is None
    assert station["pressure"] is None
    assert station["time"] == "15:30"
    assert collector.network_quality(station["network"])[0] == "official"


def test_live_collector_publishes_gualtieri_with_original_name_and_source(monkeypatch):
    monkeypatch.setattr(collector, "fetch_text", lambda url: source_table())
    monkeypatch.setattr(collector, "now_local",
                        lambda: datetime(2026, 12, 6, 15, 45, tzinfo=TZ))
    stations, meta=collector.fetch_stations()
    target=[s for s in stations if s.get("display_name") == GROUP_NAME]
    assert len(target) == 1
    station=target[0]
    assert station["name"] == CMS_REAL_NAME
    assert station["display_name"] == GROUP_NAME
    assert station["network"] == "Protezione Civile"
    assert station["source_quality"] == "official"
    assert station["status"] == "online"
    assert station["excluded_from_analysis"] is False
    assert station["updated"] == "15:30 · 15 min fa"
    assert station["altitude_m"] == 175
    assert station["temperature"] == 12.5
    assert station["humidity"] == 74
    assert station["wind"] is None
    assert station["rain_day"] == 0
    assert station["rain_1h"] is None  # A day total is not an hourly measurement.
    assert station["rain_24h"] is None
    assert meta["source"] == "Centro Meteorologico Siciliano - Database Stazioni Live"
    assert GROUP_NAME not in meta["unmatched_groups"]
    assert meta["matched_groups"] == 1
    assert meta["configured_groups"] == 9
    assert meta["online_support"] == 1


def test_stale_station_is_visible_but_excluded_from_all_analyses(monkeypatch):
    monkeypatch.setattr(collector, "fetch_text", lambda url: source_table())
    monkeypatch.setattr(collector, "now_local",
                        lambda: datetime(2026, 12, 6, 17, 15, tzinfo=TZ))
    stations, meta=collector.fetch_stations()
    station=next(s for s in stations if s.get("display_name") == GROUP_NAME)
    assert station["status"] == "test"
    assert station["status_label"] == "Dato vecchio"
    assert station["excluded_from_analysis"] is True
    assert meta["online_support"] == 0


def test_gualtieri_cannot_silently_substitute_other_networks_or_places(monkeypatch):
    fake=source_table(name="Gualtieri Sicamino' (LineaMeteo) Davis Vantage")
    monkeypatch.setattr(collector, "fetch_text", lambda url: fake)
    monkeypatch.setattr(collector, "now_local",
                        lambda: datetime(2026, 12, 6, 15, 45, tzinfo=TZ))
    stations, meta=collector.fetch_stations()
    target=[s for s in stations if s.get("display_name") == GROUP_NAME]
    assert len(target) == 1
    assert target[0]["status"] == "unknown"
    assert target[0]["temperature"] is None
    assert target[0]["excluded_from_analysis"] is True
    assert GROUP_NAME in meta["unmatched_groups"]
    assert meta["online_support"] == 0


def test_ambiguous_gualtieri_drpc_instruments_are_not_confused():
    rows={
        "Gualtieri Sicamino' (DRPC) CAE CAETech": {
            "name": "Gualtieri Sicamino' (DRPC) CAE CAETech"},
        "Gualtieri Sicamino' (DRPC) other equipment": {
            "name": "Gualtieri Sicamino' (DRPC) other equipment"},
    }
    assert collector._match_cms_station(rows, "Gualtieri Sicaminò (DRPC)") is None


def test_existing_primary_remains_unverified_and_meri_not_replaced(monkeypatch):
    monkeypatch.setattr(collector, "fetch_text", lambda url: source_table())
    monkeypatch.setattr(collector, "now_local",
                        lambda: datetime(2026, 12, 6, 15, 45, tzinfo=TZ))
    stations, meta=collector.fetch_stations()
    primary=stations[0]
    assert primary["name"] == "MeteoGiammoro"
    assert primary["excluded_from_analysis"] is True
    assert primary["temperature"] is None
    meri=next(s for s in stations if s.get("display_name") == "Merì")
    assert meri["status"] == "unknown"
    assert meri["temperature"] is None
    assert "Merì" in meta["unmatched_groups"]
