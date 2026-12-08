import json
from pathlib import Path
import pytest
import site_status


def test_tiny_status_manifest_only_publishes_timestamp():
    meta={"schema_version":"2.1","last_check_iso":"2026-12-08T17:01:00+01:00",
          "collector_errors":["private diagnostics"]}
    result=site_status.build({"meta":meta,"territory":{"secret":"not public"}})
    assert result=={"schema_version":"1.0","meteo_schema":"2.1",
                    "meteo_stamp":"2026-12-08T17:01:00+01:00"}
    assert "secret" not in json.dumps(result)
    assert "collector_errors" not in json.dumps(result)


def test_invalid_status_source_not_published():
    with pytest.raises(ValueError):
        site_status.build({"meta":{"schema_version":"2.1"}})
    with pytest.raises(ValueError):
        site_status.build({"meta":{"schema_version":"2.0",
                                   "last_check_iso":"2026-12-08T17:01:00+01:00"}})


def test_workflow_publishes_status_and_read_only_nowcast_audit():
    workflow=Path(".github/workflows/update-weather.yml").read_text()
    assert "python site_status.py --data data.json --output _site/status.json" in workflow
    assert "python nowcast_audit.py --verification verification.json --events events.json" in workflow
    js=Path("auto_refresh_ui.js").read_text()
    assert "status.json?_=" in js
    assert "if (shouldFetchData)" in js
    assert "REPOSITORY_DATA_URL" in js
    assert "PAGES_STALE_AFTER_MS" in js


def test_alert_https_cannot_be_disabled_or_mirrored():
    import collector
    assert all(collector._official_regional_url(url) for url in collector.DRPC_ALERTS_URLS)
    assert "verify=False" not in Path("collector.py").read_text()
