"""Optimistic persistence cannot erase newer genuine radar observations."""
import base64
import json
from datetime import datetime, timezone

import trajectory_observations_persist as p


NOW = datetime(2026, 12, 7, 17, tzinfo=timezone.utc)


def row(timestamp, lon):
    return {"timestamp": timestamp, "product": "SRI", "lat": 38.2, "lon": lon,
            "track_id": "real-track", "source_commit": "a" * 40,
            "association": "matched", "tracking_quality": "good"}


class Response:
    def __init__(self, status, data=None):
        self.status_code = status
        self.data = data or {}

    def json(self):
        return self.data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("Unexpected HTTP failure")


def test_persistence_merges_newer_remote_observations_after_409():
    local = {"observations": [row("2026-12-07T16:00:00+00:00", 15.1)]}
    remote = {"observations": [row("2026-12-07T16:15:00+00:00", 15.2)]}
    remote2 = {"observations": remote["observations"] + [
        row("2026-12-07T16:30:00+00:00", 15.3)
    ]}
    reads = iter([remote, remote2])
    written = []

    def get(url, headers, params, timeout):
        data = next(reads)
        return Response(200, {
            "sha": "abc123", "encoding": "base64",
            "content": base64.b64encode(json.dumps(data).encode()).decode()
        })

    def put(url, headers, json, timeout):
        written.append(__import__("json").loads(base64.b64decode(json["content"])))
        return Response(409 if len(written) == 1 else 201)

    result = p.persist(local, "sasciotto/meteo-giammoro", "test-token",
                       get=get, put=put, sleep=lambda n: None, now=NOW)
    assert result["status"] == "saved"
    assert len(written[-1]["observations"]) == 3


def test_persistence_skips_identical_archive():
    local = {"observations": [row("2026-12-07T16:00:00+00:00", 15.1)]}
    calls = []

    def get(url, headers, params, timeout):
        return Response(200, {"sha": "known", "encoding": "base64",
            "content": base64.b64encode(json.dumps(local).encode()).decode()})

    def put(*args, **kwargs):
        calls.append(True)
        return Response(201)

    result = p.persist(local, "sasciotto/meteo-giammoro", "test-token",
                       get=get, put=put, sleep=lambda n: None, now=NOW)
    assert result["status"] == "already_current"
    assert not calls
