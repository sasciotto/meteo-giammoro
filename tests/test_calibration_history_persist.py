from calibration_history_persist import merge


def row(key, time="2026-12-11T17:00:00+00:00", context=None):
    value = {"key": key, "issued_at": time, "verified_at": "2026-12-11T17:40:00+00:00",
             "predicted_event": False, "observed_event": False}
    if context is not None:
        value["issuance_context"] = context
    return value


def test_merge_keeps_new_remote_and_local_rows():
    result = merge({"rows": [row("new-remote")]}, {"rows": [row("local")]})
    assert {r["key"] for r in result["rows"]} == {"new-remote", "local"}


def test_merge_never_removes_prior_valid_issuance_context():
    context = {"source": "issuance_only", "weak_echo_nearest_km": 10}
    merged = merge({"rows": [row("k", context=context)]}, {"rows": [row("k")]})
    assert merged["rows"][0]["issuance_context"] == context
    upgraded = merge({"rows": [row("k")]}, {"rows": [row("k", context=context)]})
    assert upgraded["rows"][0]["issuance_context"] == context


def test_merge_is_idempotent():
    first = merge({"rows": [row("k")]}, {"rows": [row("k")]})
    assert merge(first, first) == first

def test_merge_keeps_newest_archive_timestamp():
    old = "2026-12-11T12:00:00+00:00"
    new = "2026-12-11T18:30:00+00:00"
    result = merge({"rows": [row("k")], "updated_at": new},
                   {"rows": [row("k")], "updated_at": old})
    assert result["updated_at"] == new
