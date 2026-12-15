from copy import deepcopy
from verification_coverage_audit import audit


def test_negative_coverage_and_no_mutation():
    def row(horizon, radar, lightning, rain, outcome="correct", observed=False):
        return {"horizon_minutes": horizon, "observed_event": observed,
                "outcome": outcome, "observation": {"radar_fresh": radar,
                "lightning_fresh": lightning, "rain_1h_mm": rain}}
    doc = {"results": [
        row(30, False, False, 0),
        row(30, None, False, 0),
        row(30, True, False, 0),
        row(60, False, False, None, "false_alarm"),
        row(120, False, False, 0, "miss", True),
        row(120, False, False, 0, "inconclusive", None),
    ]}
    original = deepcopy(doc)
    result = audit(doc)
    assert doc == original
    assert result["mode"] == "read_only"
    assert result["horizons"]["30"] == {
        "negative_rows": 3, "both_flags_false": 1,
        "both_false_rain_zero": 1, "both_false_correct": 1,
        "unknown_flags": 1, "at_least_one_fresh_flag": 1}
    assert result["horizons"]["60"] == {
        "negative_rows": 1, "both_flags_false": 1}
    assert "120" not in result["horizons"]


def test_empty_document():
    assert audit({})["horizons"] == {}
