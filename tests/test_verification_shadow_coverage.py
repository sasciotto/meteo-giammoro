from verification_engine_v2 import observation


def test_fresh_empty_scan_is_distinguished_without_reclassification():
    product = {"ok": True, "timestamp": "2026-12-15T14:30+01:00",
               "age_minutes": 9, "stats": [{"radius_km": 15,
               "coverage": "valid_pixels", "count": 1024}]}
    data = {"nowcast_tracking": {"status": "no_cell", "age_minutes": 10},
            "dpc_observations": {"products": {"SRI": product, "SRT1": product}},
            "territory": {"metrics": {"rain_1h": {"value": 0, "quality": "Radar-DPC SRT1"}}}}
    obs = observation(data)
    assert obs["radar_fresh"] is False
    assert obs["evaluable"] is True
    assert obs["event"] is False
    assert obs["coverage_shadow"]["radar_scan_fresh"] is True
    assert obs["coverage_shadow"]["sri_15km_covered"] is True
    assert obs["coverage_shadow"]["srt1_15km_covered"] is True
    product["stats"][0]["count"] = 0
    assert observation(data)["coverage_shadow"]["sri_15km_covered"] is False
    product["stats"][0]["count"] = 1024
    product["age_minutes"] = -1
    assert observation(data)["coverage_shadow"]["srt1_15km_covered"] is False


def test_missing_products_do_not_imply_coverage():
    obs = observation({})
    assert obs["evaluable"] is False
    assert obs["coverage_shadow"]["sri_15km_covered"] is False
    assert obs["coverage_shadow"]["srt1_15km_covered"] is False
