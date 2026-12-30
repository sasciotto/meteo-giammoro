"""Official warning colors require current DPC evidence; regional TLS failures fail over safely."""
from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo

import requests

import collector


NOW = datetime(2026, 12, 5, 20, 0, tzinfo=ZoneInfo("Europe/Rome"))
TARGET = collector.DPC_TARGET_ZONE


def national_html(date="05 dicembre 2026", zone=True, color="GIALLA"):
    lines = [
        f"<h1>Bollettino di Criticità del {date} ore 14:04</h1>",
        "<div>Per la giornata di oggi, sabato 5 dicembre 2026:</div>",
        f"<div>ORDINARIA CRITICITA' PER RISCHIO IDROGEOLOGICO / ALLERTA {color}:</div>",
        f"<div>Sicilia: {TARGET if zone else 'Nord-Orientale, versante ionico'}</div>",
        "<div>Per la giornata di domani, domenica 6 dicembre 2026:</div>",
    ]
    return "<html><body>" + "\n".join(lines) + "</body></html>"


def test_published_date_is_required_for_an_official_level():
    assert collector._bulletin_issued_date(
        "Bollettino di Criticità del 05 dicembre 2026 ore 14:04"
    ).isoformat() == "2026-12-05"
    try:
        collector._bulletin_issued_date("Bollettino di Criticità senza data")
        raise AssertionError("Undated source must fail closed")
    except ValueError:
        pass


def test_national_bulletin_is_current_and_explicit_for_this_zone():
    with patch.object(collector, "now_local", return_value=NOW), patch.object(
        collector, "fetch_text", return_value=national_html()
    ):
        result = collector.fetch_national_alert_target()
    assert result["status"] == "validated"
    assert result["level_class"] == "warning"
    assert result["published_date"] == "2026-12-05"
    assert result["records"][0]["target_date"] == "2026-12-05"


def test_national_bulletin_never_infers_green_when_zone_absent():
    with patch.object(collector, "now_local", return_value=NOW), patch.object(
        collector, "fetch_text", return_value=national_html(zone=False)
    ):
        result = collector.fetch_national_alert_target()
    assert result["status"] == "no_explicit_zone_level"
    assert result["level_class"] == "unknown"
    assert result["records"] == []


def test_national_bulletin_rejects_old_content_even_if_zone_has_color():
    with patch.object(collector, "now_local", return_value=NOW), patch.object(
        collector, "fetch_text", return_value=national_html(date="01 dicembre 2026")
    ):
        try:
            collector.fetch_national_alert_target()
            raise AssertionError("Old bulletin should never validate an alert")
        except ValueError as exc:
            assert "non corrente" in str(exc)


def test_national_bulletin_rejects_yesterday_after_afternoon_issue():
    with patch.object(collector, "now_local", return_value=NOW), patch.object(
        collector, "fetch_text", return_value=national_html(date="04 dicembre 2026")
    ):
        try:
            collector.fetch_national_alert_target()
            raise AssertionError("Old yesterday bulletin after 16:00 must fail closed")
        except ValueError as exc:
            assert "non corrente" in str(exc)


def test_regional_tls_failure_uses_current_national_source_without_disabling_tls():
    valid = {
        "status": "validated", "level_class": "warning",
        "level_label": "Gialla (oggi)", "validity": "oggi",
        "risks": ["idrogeologico"], "records": [],
        "published_date": "2026-12-05",
    }
    with patch.object(collector, "now_local", return_value=NOW), patch.object(
        collector, "_fetch_regional_alert_reference",
        side_effect=requests.exceptions.SSLError("certificate verify failed")
    ), patch.object(collector, "fetch_national_alert_target", return_value=valid):
        alert = collector.fetch_alert()
    assert alert["level_class"] == "warning"
    assert alert["verification_status"] == "validated"
    assert alert["regional_status"] == "unavailable"
    assert alert["regional_error_class"] == "SSLError"
    assert alert["source"] == "DPC nazionale - Bollettino di criticità/allerta"
    assert alert["url"] == collector.DPC_BULLETIN_URL
    assert "regionale temporaneamente non disponibile" in alert["text"]


def test_two_sources_unavailable_never_reuse_expired_color():
    with patch.object(collector, "now_local", return_value=NOW), patch.object(
        collector, "_fetch_regional_alert_reference", side_effect=requests.exceptions.SSLError("TLS")
    ), patch.object(collector, "fetch_national_alert_target", side_effect=ValueError("old bulletin")):
        alert = collector.fetch_alert()
    assert alert["verification_status"] == "unavailable"
    assert alert["level_class"] == "unknown"
    assert alert["level_label"] == "Da verificare"
    assert alert["url"] == collector.DPC_BULLETIN_URL
    assert "scaduti" in alert["text"]
    assert alert["national_validation"]["status"] == "unavailable"


def test_regional_date_range_rejects_previous_warning():
    assert collector._regional_alert_dates(
        "Avviso Rischio Idrogeologico per il 01-02/12/2026"
    )[1].isoformat() == "2026-12-02"
    current_html = """<html><body>
      <a href="/detail.asp">Avviso Rischio Idrogeologico per il 01-02/12/2026</a>
      </body></html>"""
    with patch.object(collector, "now_local", return_value=NOW), patch.object(
        collector, "fetch_text", return_value=current_html
    ):
        try:
            collector._fetch_regional_alert_reference()
            raise AssertionError("Expired regional link should be rejected")
        except ValueError as exc:
            assert "fuori validità" in str(exc)


def test_no_false_official_change_from_old_cached_warning():
    old = {"alert": {"level_class": "red", "level_label": "Rossa",
                      "retrieved_at": "2026-12-02T12:39:00+01:00"},
           "nowcast": {"level": "low"},
           "territory": {"metrics": {}}}
    current = {"alert": {"level_class": "warning", "level_label": "Gialla",
                         "title": "Bollettino nazionale di criticità del 2026-12-05"},
               "nowcast": {"level": "low"},
               "territory": {"metrics": {}}}
    with patch.object(collector, "now_local", return_value=NOW):
        result = collector.significant_change(old, current)
    assert result is None


def test_official_https_is_never_bypassed():
    source = __import__("pathlib").Path("collector.py").read_text(encoding="utf-8")
    assert "verify=False" not in source
    assert "verify = False" not in source
    assert "REQUESTS_CA_BUNDLE" not in source


def test_missing_regional_source_has_display_only_official_link():
    with patch.object(collector, "now_local", return_value=NOW), patch.object(
        collector, "_fetch_regional_alert_reference", side_effect=requests.exceptions.SSLError("TLS")
    ), patch.object(collector, "fetch_national_alert_target",
                    return_value={"status": "no_explicit_zone_level",
                                  "published_date": "2026-12-05", "validity": "oggi"}):
        alert = collector.fetch_alert()
    assert alert["regional_view_mode"] == "display_only"
    assert alert["regional_view_url"] == collector.DRPC_ALERTS_URLS[1]
    assert alert["level_class"] == "unknown"


def test_alert_uncertainty_not_collector_error():
    from pathlib import Path
    source = Path("collector.py").read_text(encoding="utf-8")
    assert 'errors.append("allerta: livello corrente della zona non verificabile")' not in source
    assert 'errors.append(f"allerta: {type(exc).__name__}")' not in source


def test_no_color_bulletin_explicit_no_alert_remains_unknown():
    html = ("<h1>Bollettino di Criticità del 05 dicembre 2026 ore 14:04</h1>"
            "<p>Per la giornata di oggi, sabato 5 dicembre 2026:</p>"
            "<p>Non sono previste allerte.</p>")
    with patch.object(collector, "now_local", return_value=NOW), patch.object(
        collector, "fetch_text", return_value=html
    ):
        result = collector.fetch_national_alert_target()
    assert result["status"] == "no_explicit_zone_level"
    assert result["level_class"] == "unknown"


def _redirect_response(location):
    response = requests.Response()
    response.status_code = 302
    response.headers["Location"] = location
    response._content = b""
    response._content_consumed = True
    return response


def test_regional_redirects_cannot_leave_official_https():
    import pytest
    for target in ("http://www.protezionecivilesicilia.it/it/news/",
                   "https://example.invalid/", "https://www.protezionecivilesicilia.it:8443/"):
        with patch.object(collector.SESSION, "get", return_value=_redirect_response(target)) as get:
            with pytest.raises(ValueError, match="redirect regionale non ufficiale"):
                collector.fetch_text(collector.DRPC_ALERTS_URL)
            assert get.call_count == 1
            assert get.call_args.kwargs["allow_redirects"] is False


def test_regional_redirect_to_official_https_is_allowed():
    response = requests.Response()
    response.status_code = 200
    response._content = b"Hello"
    response._content_consumed = True
    with patch.object(collector.SESSION, "get", side_effect=[
        _redirect_response("/it/news/?pageid=75"), response
    ]) as get:
        assert collector.fetch_text(collector.DRPC_ALERTS_URL) == "Hello"
        assert get.call_count == 2
        assert get.call_args.args[0] == "https://www.protezionecivilesicilia.it/it/news/?pageid=75"
        assert all(call.kwargs["allow_redirects"] is False for call in get.call_args_list)
