from datetime import datetime, timezone
from lightning_mtg_li import usable_snapshot


def test_observation_after_retrieval_is_not_usable():
    now = datetime(2026, 12, 18, 8, 0, tzinfo=timezone.utc)
    raw = {"status": "ok", "observed_at": "2026-12-18T07:55:00+00:00",
           "retrieved_at": "2026-12-18T07:40:00+00:00",
           "radii": {str(r): {"flash_count": 0} for r in (5, 10, 20, 30)}}
    assert usable_snapshot(raw, now)["status"] == "unavailable"
    assert "radii" not in usable_snapshot(raw, now)
    raw["retrieved_at"] = "2026-12-18T07:59:00+00:00"
    assert usable_snapshot(raw, now)["status"] == "ok"
