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
