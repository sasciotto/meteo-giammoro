import nowcast_v4


def test_sanitize_dew_point_when_sources_are_mixed():
    data = {
        "territory": {
            "metrics": {
                "temperature": {"value": 15.3, "quality": "Radar-DPC TEMP (rete termometrica interpolata)"},
                "humidity": {"value": 91.0, "quality": "ItaliaMeteo ICON-2I"},
                "dew_point": {"value": 17.5, "quality": "derivato da T/UR"},
            }
        }
    }
    nowcast_v4.sanitize_territory_metrics(data)
    dew = data["territory"]["metrics"]["dew_point"]
    assert dew["value"] is None
    assert "fonti diverse" in dew["quality"]


def test_sanitize_dew_point_keeps_coherent_same_source_value():
    data = {
        "territory": {
            "metrics": {
                "temperature": {"value": 19.0, "quality": "ItaliaMeteo ICON-2I"},
                "humidity": {"value": 91.0, "quality": "ItaliaMeteo ICON-2I"},
                "dew_point": {"value": 17.5, "quality": "derivato da T/UR"},
            }
        }
    }
    nowcast_v4.sanitize_territory_metrics(data)
    assert data["territory"]["metrics"]["dew_point"]["value"] == 17.5


def test_refresh_runtime_text_mentions_active_sources():
    data = {
        "territory": {},
        "models": [{"horizon": "0–3 h"}],
        "reasoning": {},
        "analysis_confidence": {"note": "vecchia nota"},
        "sources": [],
    }
    nowcast_v4.refresh_runtime_text(data)
    row = data["models"][0]
    assert "Radar-DPC" in row["models"]
    assert "MTG-LI EUMETSAT" in row["models"]
    assert "LTG/LAMPINET DPC" not in row["models"]
    external = nowcast_v4.external_lightning_map()
    assert external["role"] == "external_view_only"
    assert external["used_for_nowcast"] is False
    assert external["url"].startswith("https://map.blitzortung.org/")


def test_hazard_cell_prefers_nearer_relevant_cell_over_tracked_identity():
    data = {
        "nowcast_tracking": {
            "status": "detected",
            "product": "SRI",
            "cell": {"lat": 38.30, "lon": 15.55, "distance_km": 30.0, "peak_value": 35.0, "pixels": 60},
            "candidates": [
                {"lat": 38.30, "lon": 15.55, "distance_km": 30.0, "peak_value": 35.0, "pixels": 60, "relevance": 90},
                {"lat": 38.21, "lon": 15.34, "distance_km": 4.0, "peak_value": 12.0, "pixels": 12, "relevance": 30},
            ],
        }
    }
    nowcast_v4.attach_hazard_cells(data)
    tr = data["nowcast_tracking"]
    assert tr["tracked_cell"]["distance_km"] == 30.0
    assert tr["hazard_cell"]["distance_km"] == 4.0
    assert tr["hazard_same_as_tracked"] is False
    assert tr["hazard_cell"]["hazard_score"] > 0


def test_hazard_score_penalizes_distance_strongly():
    near = {"distance_km": 5, "peak_value": 10, "pixels": 10}
    far = {"distance_km": 30, "peak_value": 25, "pixels": 20}
    assert nowcast_v4.hazard_score(near, "SRI") > nowcast_v4.hazard_score(far, "SRI")


def test_suspect_short_interval_jump_invalidates_projection():
    data = {
        "nowcast": {"note": "Nucleo radar a circa 36 km E di Giammoro, picco 31.5 dBZ; movimento WSW a ~22.5 km/h. In avvicinamento; minima distanza proiettata ~8.7 km."},
        "nowcast_tracking": {
            "status": "detected",
            "association": {"status": "matched", "score": 12.2, "predicted_error_km": 10.5, "implied_speed_kmh": 110.3},
            "track_history": [
                {"timestamp": "2026-10-16T13:55+02:00", "lat": 38.17759, "lon": 15.83344},
                {"timestamp": "2026-10-16T14:00+02:00", "lat": 38.19325, "lon": 15.73013},
            ],
            "motion": {
                "status": "tracked",
                "speed_kmh": 22.5,
                "approaching": True,
                "eta_minutes": 90,
                "closest_approach_km": 8.7,
                "closest_approach_minutes": 93,
                "fit_residual_km": 3.2,
            },
        },
    }
    quality = nowcast_v4.assess_tracking_quality(data)
    motion = data["nowcast_tracking"]["motion"]
    assert quality["status"] == "suspect"
    assert motion["status"] == "suspect_association"
    assert motion["approaching"] is False
    assert motion["eta_minutes"] is None
    assert "traiettoria non validata" in data["nowcast"]["note"]


def test_confidence_is_capped_when_tracking_is_suspect():
    data = {
        "analysis_confidence": {"score": 100, "components": {}},
        "nowcast_tracking": {"track_quality": {"status": "suspect", "penalty_points": 18}},
    }
    nowcast_v4.calibrate_confidence(data)
    assert data["analysis_confidence"]["score"] <= 75
    assert data["analysis_confidence"]["components"]["tracking_quality_adjustment"] == -18


def test_tracking_quality_is_unavailable_without_cell():
    data = {
        "nowcast_tracking": {
            "status": "no_cell",
            "association": {"status": "no_candidate"},
            "motion": {"status": "unavailable"},
        }
    }
    quality = nowcast_v4.assess_tracking_quality(data)
    assert quality["status"] == "unavailable"
    assert data["nowcast_evidence"]["tracking_quality"].startswith("Tracking radar non disponibile")




def test_blitzortung_is_embedded_for_viewing_only():
    from pathlib import Path

    html = Path("index.html").read_text(encoding="utf-8")
    assert "https://map.blitzortung.org/index.php?" in html
    assert "Blitzortung.org" in html
    assert "non è una fonte per allerte" in html
    assert "fetch_lightning(" not in Path("nowcast_v4.py").read_text(encoding="utf-8")
    assert "lightning_mtg_li.read_snapshot()" in Path("nowcast_v4.py").read_text(encoding="utf-8")


def test_workflow_has_no_eumetsat_lightning_keys_but_keeps_solar():
    from pathlib import Path

    workflow = Path(".github/workflows/update-weather.yml").read_text(encoding="utf-8")
    assert "EUMETSAT_CONSUMER_KEY" not in workflow
    assert "EUMETSAT_CONSUMER_SECRET" not in workflow
    assert "LSASAF_USERNAME" in workflow
    assert "LSASAF_PASSWORD" in workflow


def test_valid_mtg_li_is_used_only_when_dpc_lightning_unavailable(monkeypatch):
    import nowcast_v2
    satellite = {
        "status": "ok", "source": "EUMETSAT MTG Lightning Imager",
        "radii": {str(r): {"flash_count": 1} for r in (5, 10, 20, 30)},
        "age_minutes": 10,
    }
    monkeypatch.setattr(nowcast_v2, "enhanced_confidence", lambda data, tracking, lightning: {"source": lightning["source"]})
    data = {"lightning": {"status": "unavailable"}, "nowcast_tracking": {}}
    assert nowcast_v4.use_validated_satellite_lightning(data, satellite)
    assert data["lightning"]["source"] == satellite["source"]
    assert "EUMETSAT" in data["nowcast_evidence"]["lightning"]
    assert data["analysis_confidence"]["source"] == satellite["source"]

    dpc = {"lightning": {"status": "ok", "source": "DPC"}}
    assert not nowcast_v4.use_validated_satellite_lightning(dpc, satellite)
    assert dpc["lightning"]["source"] == "DPC"

    stale = {"lightning": {"status": "unavailable"}}
    assert not nowcast_v4.use_validated_satellite_lightning(stale, {"status": "stale"})
    assert stale["lightning"]["status"] == "unavailable"



def test_ambiguous_association_is_suspect_and_suppresses_eta():
    data = {"nowcast_tracking": {
        "status": "detected",
        "association": {"status": "ambiguous"},
        "motion": {
            "status": "ambiguous_association", "approaching": True,
            "eta_minutes": 9, "closest_approach_km": 1.5,
            "closest_approach_minutes": 12,
        },
        "track_history": [],
    }}
    quality = nowcast_v4.assess_tracking_quality(data)
    assert quality["status"] == "suspect"
    assert quality["penalty_points"] > 0
    motion = data["nowcast_tracking"]["motion"]
    assert motion["status"] == "ambiguous_association"
    assert motion["approaching"] is False
    assert motion["eta_minutes"] is None
    assert motion["closest_approach_km"] is None
    assert motion["closest_approach_minutes"] is None
    assert "non univoca" in data["nowcast_evidence"]["tracking_quality"]


def _radar_track(timestamp, lon=15.10, track_id="SRI-track", association="matched", quality="good"):
    return {
        "status": "detected", "timestamp": timestamp, "age_minutes": 5,
        "product": "SRI", "track_id": track_id,
        "cell": {"lat": 38.2, "lon": lon},
        "association": {"status": association},
        "track_quality": {"status": quality},
        "motion": {"status": "tracked", "speed_kmh": 24, "direction_deg": 90},
    }


def test_trajectory_verification_only_uses_same_track_with_matching_horizon():
    first = {"nowcast_tracking": _radar_track("2026-12-07T10:00:00+00:00")}
    nowcast_v4.update_trajectory_verification(first, {})
    start = first["nowcast_tracking"]["trajectory_verification"]
    assert {p["horizon_minutes"] for p in start["pending"]} == {15, 30}
    assert start["horizons"]["15"]["samples"] == 0

    second = {"nowcast_tracking": _radar_track("2026-12-07T10:15:00+00:00", lon=15.17)}
    nowcast_v4.update_trajectory_verification(second, first)
    current = second["nowcast_tracking"]["trajectory_verification"]
    assert current["horizons"]["15"]["samples"] == 1
    assert current["horizons"]["30"]["samples"] == 0
    assert current["results"][0]["error_km"] >= 0
    assert current["results"][0]["metric_version"] == "centroid-position-v1"

    third = {"nowcast_tracking": _radar_track("2026-12-07T10:30:00+00:00", lon=15.24)}
    nowcast_v4.update_trajectory_verification(third, second)
    latest = third["nowcast_tracking"]["trajectory_verification"]
    assert latest["horizons"]["30"]["samples"] == 1
    assert latest["horizons"]["15"]["samples"] == 2


def test_trajectory_verification_rejects_identity_change_and_ambiguity():
    first = {"nowcast_tracking": _radar_track("2026-12-07T10:00:00+00:00")}
    nowcast_v4.update_trajectory_verification(first, {})
    changed = {"nowcast_tracking": _radar_track("2026-12-07T10:15:00+00:00", track_id="different")}
    nowcast_v4.update_trajectory_verification(changed, first)
    assert changed["nowcast_tracking"]["trajectory_verification"]["horizons"]["15"]["samples"] == 0

    ambiguous = {"nowcast_tracking": _radar_track("2026-12-07T10:15:00+00:00",
                                                    association="ambiguous", quality="suspect")}
    nowcast_v4.update_trajectory_verification(ambiguous, first)
    verification = ambiguous["nowcast_tracking"]["trajectory_verification"]
    assert verification["horizons"]["15"]["samples"] == 0
    assert verification["pending"] == []


def test_trajectory_verification_skips_stale_observations_and_missing_radar():
    first = {"nowcast_tracking": _radar_track("2026-12-07T10:00:00+00:00")}
    nowcast_v4.update_trajectory_verification(first, {})
    stale = {"nowcast_tracking": _radar_track("2026-12-07T10:15:00+00:00")}
    stale["nowcast_tracking"]["age_minutes"] = 75
    nowcast_v4.update_trajectory_verification(stale, first)
    assert stale["nowcast_tracking"]["trajectory_verification"]["horizons"]["15"]["samples"] == 0
    unavailable = {"nowcast_tracking": {"status": "no_data", "motion": {"status": "unavailable"}}}
    nowcast_v4.update_trajectory_verification(unavailable, first)
    assert unavailable["nowcast_tracking"]["trajectory_verification"]["horizons"]["15"]["samples"] == 0
    assert len(unavailable["nowcast_tracking"]["trajectory_verification"]["pending"]) == 2



def test_trajectory_reliability_requires_samples_from_distinct_nuclei():
    previous = {"nowcast_tracking": {
        "trajectory_verification": {
            "results": [
                {"horizon_minutes": 15, "error_km": 0.5 + i * 0.1,
                 "track_id": "storm-A", "metric_version": "centroid-position-v1"}
                for i in range(12)
            ],
            "pending": [],
        },
    }}
    data = {"nowcast_tracking": {"status": "no_data"}}
    nowcast_v4.update_trajectory_verification(data, previous)
    h = data["nowcast_tracking"]["trajectory_verification"]["horizons"]["15"]
    assert h["samples"] == 12
    assert h["distinct_tracks"] == 1
    assert h["assessment"] == "insufficient_sample"
    assert h["median_error_km"] is not None
    assert h["p90_error_km"] is not None


def test_trajectory_reliability_descriptive_only_after_three_tracks_and_ten_samples():
    rows = [
        {"horizon_minutes": 30, "error_km": float(i),
         "track_id": ["storm-A", "storm-B", "storm-C"][i % 3],
         "metric_version": "centroid-position-v1"}
        for i in range(1, 11)
    ]
    rows.append({"horizon_minutes": 30, "error_km": 9999,
                 "track_id": "legacy", "metric_version": "old"})
    previous = {"nowcast_tracking": {"trajectory_verification": {
        "results": rows, "pending": [],
    }}}
    data = {"nowcast_tracking": {"status": "no_data"}}
    nowcast_v4.update_trajectory_verification(data, previous)
    h = data["nowcast_tracking"]["trajectory_verification"]["horizons"]["30"]
    assert h["samples"] == 10
    assert h["distinct_tracks"] == 3
    assert h["assessment"] == "descriptive"
    assert h["median_error_km"] == 5.5
    assert h["p90_error_km"] == 9.0
    assert h["mean_error_km"] == 5.5
    assert data["nowcast_tracking"]["trajectory_verification"]["metric_version"] == "centroid-position-v1"



def test_far_eolian_nucleus_is_surveilled_not_misclassified_as_local_hazard():
    data={"nowcast_tracking":{
        "status":"detected","product":"SRI",
        "cell":{"lat":38.55,"lon":14.95,"distance_km":52.0,
                "peak_value":8.0,"pixels":16},
        "candidates":[{"lat":38.55,"lon":14.95,"distance_km":52.0,
                       "peak_value":8.0,"pixels":16}],
    }}
    nowcast_v4.attach_hazard_cells(data)
    tr=data["nowcast_tracking"]
    assert tr["tracked_cell"]["distance_km"]==52.0
    assert tr["hazard_cell"]=={}
    assert "oltre 45 km" in tr["hazard_note"]


def test_two_frame_tracking_is_provisional_even_with_good_association():
    data = {
        "nowcast_tracking": {
            "status": "detected",
            "association": {
                "status": "matched", "score": 2.0,
                "predicted_error_km": 0.6, "implied_speed_kmh": 20,
            },
            "track_history": [
                {"timestamp": "2026-12-10T15:40:00+01:00"},
                {"timestamp": "2026-12-10T16:05:00+01:00"},
            ],
            "motion": {
                "status": "tracked", "frames": 2,
                "approaching": True, "closest_approach_km": 20,
            },
        },
    }
    quality = nowcast_v4.assess_tracking_quality(data)
    assert quality["status"] == "degraded"
    assert "due scansioni" in " ".join(quality["reasons"])

def test_mtg_missing_does_not_invent_zero_flashes_or_keep_obsolete_dpc_message():
    data = {
        "lightning": {"status": "unavailable", "source": "Radar-DPC LTG / LAMPINET"},
        "nowcast": {"note": "Radar disponibile. LTG/LAMPINET non disponibile in questo ciclo; nessun dato di fulminazione viene inventato."},
        "nowcast_evidence": {},
    }
    nowcast_v4.reconcile_unavailable_lightning(data, {
        "status": "stale", "age_minutes": 70, "observed_at": "2026-12-11T17:00:00+00:00",
    })
    assert data["lightning"]["source"] == nowcast_v4.lightning_mtg_li.SOURCE
    assert data["lightning"]["status"] == "stale"
    assert "radii" not in data["lightning"]
    assert "MTG-LI" in data["nowcast"]["note"]
    assert "LTG/LAMPINET non disponibile" not in data["nowcast"]["note"]


def test_available_dpc_lightning_is_preserved_when_satellite_stale():
    data = {"lightning": {"status": "ok", "source": "DPC", "radii": {"10": {"frequency_sum": 3}}}}
    nowcast_v4.reconcile_unavailable_lightning(data, {"status": "stale"})
    assert data["lightning"]["source"] == "DPC"
    assert data["lightning"]["radii"]["10"]["frequency_sum"] == 3
