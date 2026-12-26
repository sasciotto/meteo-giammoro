from datetime import datetime
from zoneinfo import ZoneInfo

import collector


def test_dew_point():
    td = collector.dew_point_c(20.0, 50.0)
    assert 9.0 < td < 10.0


def test_parse_cms_table():
    html = """
    <table><thead><tr>
      <th>Nome Stazione</th><th>Pr</th><th>Alt</th><th>Temp</th><th>Max</th><th>Min</th><th>Umid</th><th>Vento</th><th>Raff</th><th>Dir</th><th>P.Day</th><th>P.Mese</th><th>P.Anno</th><th>Press</th><th>Ore</th><th>Rete</th>
    </tr></thead><tbody><tr>
      <td>Santa Lucia del Mela (DRPC)</td><td>ME</td><td>418</td><td>22.1</td><td>27.7</td><td>20.8</td><td>75</td><td>-</td><td>-</td><td>-</td><td>0</td><td>4.2</td><td>503.5</td><td>-</td><td>19:20</td><td>Protezione Civile</td>
    </tr></tbody></table>
    """
    rows = collector.parse_cms_table(html)
    assert rows["Santa Lucia del Mela (DRPC)"]["temperature"] == 22.1
    assert rows["Santa Lucia del Mela (DRPC)"]["rain_day"] == 0


def test_station_age():
    tz = ZoneInfo("Europe/Rome")
    now = datetime(2026, 10, 9, 20, 0, tzinfo=tz)
    status, _, age = collector.station_age_status("19:30", now)
    assert status == "online"
    assert age == 30


def test_alert_parser():
    text = "ZONA A RISCHIO IDROGEOLOGICO ARANCIONE per la giornata successiva"
    level, label, note = collector.parse_alert_level_from_text(text)
    assert level == "orange"
    assert label == "Arancione"
    assert "zona A" in note


def test_alert_class_normalization():
    assert collector.normalize_alert_class("GIALLA") == "warning"
    assert collector.normalize_alert_class("arancione") == "orange"
    assert collector.normalize_alert_class("ROSSA") == "red"
    assert collector.normalize_alert_class("verde") == "low"

def test_parse_national_bulletin_target():
    text = """
    Per la giornata di domani, sabato 10 ottobre 2026:
    MODERATA CRITICITA' PER RISCHIO TEMPORALI / ALLERTA ARANCIONE:
    Sicilia: Nord-Orientale, versante ionico, Nord-Orientale, versante tirrenico e isole Eolie
    ORDINARIA CRITICITA' PER RISCHIO IDRAULICO / ALLERTA GIALLA:
    Sicilia: Nord-Orientale, versante tirrenico e isole Eolie
    """
    rows = collector.parse_national_bulletin_text(text)
    assert len(rows) == 2
    assert rows[0]["level_class"] == "orange"
    assert rows[0]["day"] == "domani"

def test_significant_change_gust_threshold():
    previous = {
        "alert": {"level_class": "warning", "level_label": "Gialla"},
        "nowcast": {"level": "low", "label": "Basso"},
        "territory": {"metrics": {"gust": {"value": 25}}},
    }
    current = {
        "alert": {"level_class": "warning", "level_label": "Gialla"},
        "nowcast": {"level": "low", "label": "Basso"},
        "territory": {"metrics": {"gust": {"value": 55}}},
    }
    change = collector.significant_change(previous, current)
    assert change is not None
    assert "raffiche" in change["title"].lower()


def test_parse_cms_current_headers_and_instrument_suffix():
    html = """
    <table><thead><tr>
      <th>Nome Stazione</th><th>Pr</th><th>Quota</th><th>Temp</th><th>Max</th>
      <th>Min</th><th>Umidità</th><th>Rugiada</th><th>Vento</th><th>Raffica</th>
      <th>Dir</th><th>Pioggia</th><th>Mese</th><th>Pressione</th>
      <th>Ora</th><th>Rete</th><th>Dettagli</th>
    </tr></thead><tbody>
      <tr>
        <td>Milazzo - Piana Ecowitt WS2910 - Schermatura Originaria</td>
        <td>ME</td><td>14</td><td>22.5</td><td>25.2</td><td>18.1</td>
        <td>63</td><td>15</td><td>12</td><td>20</td><td>NE</td>
        <td>2.4</td><td>51.0</td><td>1016.2</td><td>13:20</td><td>Ecowitt</td><td>Dettagli</td>
      </tr>
      <tr>
        <td>Messina (SIAS) Campbell CR1000 + MTX + Gill</td>
        <td>ME</td><td>55</td><td>21.0</td><td>23</td><td>19</td>
        <td>67</td><td>14</td><td>5</td><td>9</td><td>E</td>
        <td>0</td><td>15</td><td>1015.0</td><td>13:15</td><td>SIAS</td><td>Dettagli</td>
      </tr>
    </tbody></table>
    """
    rows = collector.parse_cms_table(html)
    selected = collector._match_cms_station(rows, "Milazzo - Piana")
    assert selected["name"] == "Milazzo - Piana Ecowitt WS2910 - Schermatura Originaria"
    assert selected["temperature"] == 22.5
    assert selected["humidity"] == 63
    assert selected["rain_day"] == 2.4
    assert selected["rain_month"] == 51.0
    assert selected["rain_year"] is None  # Current source does not include year.
    assert selected["pressure"] == 1016.2
    assert selected["time"] == "13:20"
    assert selected["altitude_m"] == 14
    assert collector._match_cms_station(rows, "Messina (SIAS)")["name"].startswith("Messina (SIAS)")


def test_cms_matching_never_substitutes_different_stations():
    rows = {
        "Milazzo - Piana Ecowitt WS2910": {"name": "Milazzo - Piana Ecowitt WS2910"},
        "Milazzo - Piana Davis VP2": {"name": "Milazzo - Piana Davis VP2"},
        "Messina (LineaMeteo) Sainlogic": {"name": "Messina (LineaMeteo) Sainlogic"},
    }
    assert collector._match_cms_station(rows, "Milazzo - Piana") is None
    assert collector._match_cms_station(rows, "Messina (SIAS)") is None
    assert collector._match_cms_station(rows, "Merì") is None


def test_cms_repeated_footer_headers_do_not_discard_all_rows():
    headers = "<tr><th>Nome Stazione</th><th>Temp</th><th>Ora</th></tr>"
    html = (
        "<table><thead>" + headers + "</thead>"
        "<tbody><tr><td>Milazzo - Piana Ecowitt WS2910</td><td>24.1</td>"
        "<td>13:40</td></tr></tbody>"
        "<tfoot>" + headers + "</tfoot></table>"
    )
    rows = collector.parse_cms_table(html)
    assert len(rows) == 1
    assert collector._match_cms_station(rows, "Milazzo - Piana")["temperature"] == 24.1



def test_regional_official_https_fallback_uses_verified_dated_notice(monkeypatch):
    from datetime import date
    from requests.exceptions import SSLError
    class Clock:
        @staticmethod
        def date():
            return date(2026, 12, 8)
    class Today:
        def date(self):
            return date(2026, 12, 8)
    monkeypatch.setattr(collector, "now_local", lambda: Today())
    calls = []
    def fetch(url):
        calls.append(url)
        if url == collector.DRPC_ALERTS_URL:
            raise SSLError("certificate validation failed")
        if url == collector.DRPC_ALERTS_URLS[1]:
            return ('<a href="/it/news/notice123.asp">'
                    'Avviso Rischio Idrogeologico per il 08-09/12/2026</a>')
        return '<a href="/docs/avviso.pdf">PDF ufficiale</a>'
    monkeypatch.setattr(collector, "fetch_text", fetch)
    value = collector._fetch_regional_alert_reference()
    assert value["listing_url"] == collector.DRPC_ALERTS_URLS[1]
    assert value["url"] == "https://www.protezionecivilesicilia.it/docs/avviso.pdf"
    assert len(calls) == 3


def test_regional_sources_reject_unofficial_or_insecure_links(monkeypatch):
    from datetime import date
    class Today:
        def date(self):
            return date(2026, 12, 8)
    monkeypatch.setattr(collector, "now_local", lambda: Today())
    monkeypatch.setattr(collector, "fetch_text", lambda url:
        '<a href="https://attacker.example/notice">'
        'Avviso Rischio Idrogeologico per il 08-09/12/2026</a>')
    import pytest
    with pytest.raises(ValueError):
        collector._fetch_regional_alert_reference()
    assert not collector._official_regional_url("http://www.protezionecivilesicilia.it/it/news/")
    assert not collector._official_regional_url("https://attacker.example/notices")


def test_dpc_download_renews_signed_url(monkeypatch):
    from unittest.mock import Mock
    import pytest
    import requests

    for status in (403, 503):
        session = Mock()
        first, second = Mock(), Mock()
        first.json.return_value = {"url": "https://example.test/old?X-Amz-Signature=secret"}
        second.json.return_value = {"url": "https://example.test/new"}
        failed, success = Mock(status_code=status), Mock(status_code=200)
        success.content = b"raster"
        session.post.side_effect = [first, second]
        session.get.side_effect = [failed, success]
        monkeypatch.setattr(collector, "SESSION", session)
        assert collector.dpc_download_product("SRI", 123) == b"raster"
        assert session.post.call_count == 2
        assert session.post.call_args_list[0].kwargs["json"] == session.post.call_args_list[1].kwargs["json"]

    session = Mock()
    session.post.return_value = first
    response = requests.Response()
    response.status_code = 403
    failed.raise_for_status.side_effect = requests.HTTPError("secret", response=response)
    failed.status_code = 403
    session.get.return_value = failed
    monkeypatch.setattr(collector, "SESSION", session)
    with pytest.raises(requests.HTTPError):
        collector.dpc_download_product("SRI", 123)
    assert session.get.call_count == 2


def test_dpc_public_errors_do_not_expose_signed_urls(monkeypatch):
    import requests

    response = requests.Response()
    response.status_code = 403

    def fetch(product, radii):
        if product == "SRI":
            raise requests.HTTPError("https://example.test/?X-Amz-Signature=secret", response=response)
        return {"product": product, "ok": True}

    monkeypatch.setattr(collector, "fetch_dpc_product_point", fetch)
    result = collector.fetch_dpc_observations()
    assert result["products"]["SRI"]["error"] == "HTTP 403"
    assert result["errors"] == ["SRI: HTTP 403"]
    assert result["products"]["VMI"]["ok"]
    assert "secret" not in str(result)
