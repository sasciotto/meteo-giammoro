import json
import unittest
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError

import public_dashboard_monitor as monitor


NOW = datetime(2026, 12, 17, 12, 30, tzinfo=timezone.utc)


def payload(stamp=None, *, collector="ok", alert="unknown"):
    stamp = stamp or NOW - timedelta(minutes=5)
    return {
        "": b'<html><title>Meteo Giammoro</title><script src="forecast_dashboard.js"></script></html>',
        "forecast_dashboard.js": b"window.renderForecastDashboard = function() {}",
        "status.json": json.dumps({"schema_version": "1.0", "meteo_schema": "2.1",
                                   "meteo_stamp": stamp.isoformat()}).encode(),
        "data.json": json.dumps({"meta": {"schema_version": "2.1",
                                            "last_check_iso": stamp.isoformat(),
                                            "collector_status": collector},
                                "territory": {}, "home_summary": {},
                                "alert": {"level_class": alert, "regional_status": "available"}}).encode(),
    }


class PublicMonitorTests(unittest.TestCase):
    def test_fresh_valid_pages(self):
        result = monitor.probe(payload(alert="green").__getitem__, now=NOW)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["ages_minutes"]["data.json"], 5)
        self.assertEqual(len(result["endpoints"]), 4)

    def test_unavailable_official_alert_does_not_make_pages_down(self):
        data = payload(collector="degraded")
        raw = json.loads(data["data.json"])
        raw["alert"]["regional_status"] = "unavailable"
        data["data.json"] = json.dumps(raw).encode()
        result = monitor.probe(data.__getitem__, now=NOW)
        self.assertEqual(result["status"], "ok_with_warnings")
        self.assertIn("official alert level not verified", result["warnings"])
        self.assertIn("collector degraded", result["warnings"])
        self.assertIn("regional alert source unavailable", result["warnings"])
        self.assertFalse(result["meteorological_thresholds_changed"])

    def test_stale_data(self):
        result = monitor.probe(payload(NOW - timedelta(minutes=46)).__getitem__, now=NOW)
        self.assertEqual(result["status"], "failed")
        self.assertTrue(any("stale" in error for error in result["errors"]))

    def test_future_or_naive_timestamp(self):
        future = monitor.probe(payload(NOW + timedelta(minutes=6)).__getitem__, now=NOW)
        naive = monitor.probe(payload(NOW.replace(tzinfo=None)).__getitem__, now=NOW)
        self.assertEqual(future["status"], "failed")
        self.assertEqual(naive["status"], "failed")

    def test_mismatch_and_error_html(self):
        data = payload()
        data["status.json"] = payload(NOW - timedelta(minutes=10))["status.json"]
        data["forecast_dashboard.js"] = b"<html>not available</html>"
        result = monitor.probe(data.__getitem__, now=NOW)
        self.assertEqual(result["status"], "failed")
        self.assertIn("status/data timestamp mismatch", result["errors"])
        self.assertEqual(result["endpoints"]["forecast_dashboard.js"], "failed")

    def test_http_failure_does_not_skip_other_checks(self):
        data = payload()
        def fetch(path):
            if not path:
                raise HTTPError(monitor.BASE, 503, "unavailable", {}, None)
            return data[path]
        result = monitor.probe(fetch, now=NOW)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["endpoints"]["/"], "failed")
        self.assertEqual(result["endpoints"]["data.json"], "ok")

    def test_schema_incomplete(self):
        data = payload()
        data["data.json"] = b'{"meta":{"schema_version":"2.1"}}'
        self.assertEqual(monitor.probe(data.__getitem__, now=NOW)["status"], "failed")


if __name__ == "__main__":
    unittest.main()
