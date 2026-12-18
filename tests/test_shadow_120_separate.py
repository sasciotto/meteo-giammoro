from nowcast_historical_replay import radar_shadow_experiment


def test_120_shadow_is_separate_and_read_only():
    original = radar_shadow_experiment([])
    extended = radar_shadow_experiment([], horizons=(120,))
    assert set(original["horizons"]) == {"30", "60"}
    assert set(extended["horizons"]) == {"120"}
    assert extended["horizons"]["120"]["status"] == "insufficient_issuance_data"
    assert extended["automatic_threshold_changes"] is False
    assert extended["recommended_operational_strategy"] is None
    assert extended["policy"]["holdout_embargo_minutes"] == 120
