import nowcast_audit


def test_audit_uses_cumulative_metrics_not_truncated_archive():
    verification={"updated_at":"2026-12-08T15:00:00Z","summary":{
        "metric_version":"local-event-v2",
        "cumulative_by_horizon":{"30":{
            "samples":1000,"true_positive":10,"false_negative":20,
            "false_positive":5,"true_negative":965,
            "event_samples":30,"event_detection_percent":33.3,
            "precision_percent":66.7,"false_alarm_ratio_percent":33.3,"csi_percent":28.6}}}}
    events={"verification_event_archive":[
        {"horizon_minutes":30,"outcome":"miss",
         "predicted_event":False,"observed_event":True,
         "prediction_reasons":[],"observation":{"event_drivers":["radar"]}},
        {"horizon_minutes":30,"outcome":"false_alarm",
         "predicted_event":True,"observed_event":False,
         "prediction_reasons":["nucleo radar locale"],"observation":{}},
    ]}
    result=nowcast_audit.audit(verification,events)
    assert result["status"]=="available"
    assert result["automatic_threshold_changes"] is False
    h=result["horizons"]["30"]
    assert h["cumulative"]["false_negative"]==20
    assert h["archive_reasons"]["miss"]["archive_cases"]==1
    assert h["archive_reasons"]["false_alarm"]["prediction_reasons"][0]["count"]==1


def test_missing_cumulative_metrics_never_becomes_zero_events():
    result=nowcast_audit.audit({},{"verification_event_archive":[]})
    assert result["status"]=="unavailable"
    assert result["horizons"]["60"]["cumulative"]["samples"] is None


def test_real_archive_missed_event_classification_not_silently_ignored():
    verification={"summary":{"metric_version":"local-event-v2",
        "cumulative_by_horizon":{"120":{"samples":100,"false_negative":35}}}}
    events={"verification_event_archive":[
        {"horizon_minutes":120,"outcome":"missed_event",
         "predicted_event":False,"observed_event":True,
         "observation":{"radar_fresh":False,"event_drivers":["pioggia locale"]}},
        {"horizon_minutes":120,"outcome":"false_alarm",
         "predicted_event":True,"observed_event":False,
         "prediction_reasons":["nucleo radar vicino"],
         "observation":{"radar_fresh":True}}
    ]}
    got=nowcast_audit.audit(verification,events)
    reasons=got["horizons"]["120"]["archive_reasons"]
    assert reasons["miss"]["archive_cases"] == 1
    assert reasons["miss"]["observation_coverage"]["radar_non_recente_alla_verifica"] == 1
    assert reasons["miss"]["observation_drivers"][0]["driver"]=="pioggia locale"
    assert reasons["false_alarm"]["archive_cases"]==1
    assert got["horizons"]["120"]["cumulative"]["false_negative"]==35


def test_shadow_comparison_requires_event_and_non_event_outcomes():
    rows=[{"horizon_minutes":30,"outcome":"correct","observed_event":False,
           "predicted_event":False,"predicted_watch":True} for _ in range(50)]
    got=nowcast_audit.rolling_shadow(rows)
    h=got["horizons"]["30"]
    assert got["status"]=="not_evaluable"
    assert h["observed_event_rows"]==0
    assert h["comparison_ready"] is False
    assert h["counts"]["current_event"]["tn"]==50
    assert h["counts"]["exploratory_watch"]["fp"]==50


def test_shadow_uses_only_complete_paired_validated_rows():
    rows=[
        {"horizon_minutes":30,"outcome":"missed_event","observed_event":True,
         "predicted_event":False,"predicted_watch":True},
        {"horizon_minutes":30,"outcome":"inconclusive","observed_event":True,
         "predicted_event":False,"predicted_watch":True},
        {"horizon_minutes":30,"observed_event":None,
         "predicted_event":False,"predicted_watch":False},
    ]
    got=nowcast_audit.rolling_shadow(rows)["horizons"]["30"]
    assert got["evaluated_rows"]==1
    assert got["counts"]["current_event"]["fn"]==1
    assert got["counts"]["exploratory_watch"]["tp"]==1

