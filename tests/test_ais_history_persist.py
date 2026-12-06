"""Optimistic GitHub persistence of *aggregate* AIS history after conflicts."""
import base64
import json
from datetime import datetime, timedelta, timezone

import ais_history_persist as persistence
import ais_history_update as history

NOW=datetime(2026,12,6,18,40,tzinfo=timezone.utc)


def archive(count, when, context=False):
    row={"at":when.isoformat(timespec="minutes").replace("+00:00","Z"), "status":"ok","count":count}
    if context:
        row["weather"]={
            "wind":{"issued_at":(when-timedelta(minutes=2)).isoformat(),
                    "valid_at":when.replace(minute=0).isoformat(),
                    "speed_kmh":11,"gust_kmh":18},
            "sea":{"issued_at":(when-timedelta(minutes=15)).isoformat(),
                   "valid_at":when.replace(minute=0).isoformat(),
                   "wave_height_m":0.5,"wave_period_s":4},
        }
    return {"schema_version":"1.0", "records":[row]}


class Response:
    def __init__(self,status,body=None):
        self.status_code=status
        self.body=body
    def raise_for_status(self):
        if self.status_code>=400:
            raise ValueError(f"status {self.status_code}")
    def json(self):
        return self.body


def payload(archive_data,sha="old"):
    return {"sha":sha, "encoding":"base64",
            "content":base64.b64encode(json.dumps(archive_data).encode()).decode()}


def test_merges_current_remote_with_paired_local_and_strips_sensitive_fields():
    remote=archive(18,NOW-timedelta(minutes=20))
    local=archive(25,NOW-timedelta(minutes=5),context=True)
    local["records"][0]["mmsi"]="247123456"
    calls=[]
    def get(*args,**kwargs):
        return Response(200,payload(remote))
    def put(url,headers,json,timeout):
        calls.append(json)
        return Response(201,{})
    result=persistence.persist(local,"sasciotto/meteo-giammoro","test-token",
                                get=get,put=put,sleep=lambda _:None,now=NOW)
    assert result=={"status":"saved","records":2}
    assert len(calls)==1
    assert calls[0]["sha"]=="old"
    saved=json.loads(base64.b64decode(calls[0]["content"]).decode())
    assert len(saved["records"])==2
    assert saved["records"][0]["count"]==18
    assert saved["records"][1]["count"]==25
    assert saved["records"][1]["weather"]["wind"]["speed_kmh"]==11
    assert "mmsi" not in json.dumps(saved)
    assert "longitude" not in json.dumps(saved)
    assert "latitude" not in json.dumps(saved)


def test_does_not_create_new_commit_if_already_persisted():
    local=archive(23,NOW-timedelta(minutes=5))
    def put(*args,**kwargs):
        raise AssertionError("Should not PUT duplicate contents")
    result=persistence.persist(local,"sasciotto/meteo-giammoro","token",
        get=lambda *a,**k:Response(200,payload(local)),put=put,
        sleep=lambda _:None,now=NOW)
    assert result["status"]=="already_current"


def test_retries_sha_conflict_and_merges_new_remote_samples():
    local=archive(26,NOW-timedelta(minutes=5),context=True)
    old=archive(22,NOW-timedelta(minutes=25))
    additional=archive(24,NOW-timedelta(minutes=10))
    remote=old
    saved=[]
    def get(*args,**kwargs):
        return Response(200,payload(remote,sha="next"+str(len(saved))))
    def put(url,headers,json,timeout):
        nonlocal remote
        saved.append(json)
        if len(saved)==1:
            remote={"records":old["records"]+additional["records"]}
            return Response(409)
        return Response(200)
    result=persistence.persist(local,"sasciotto/meteo-giammoro","token",
        get=get,put=put,sleep=lambda _:None,now=NOW)
    assert result=={"status":"saved","records":3}
    assert len(saved)==2
    merged=json.loads(base64.b64decode(saved[-1]["content"]).decode())
    assert [x["count"] for x in merged["records"]]==[22,24,26]


def test_upgrade_same_minute_preserves_model_context():
    sample=NOW-timedelta(minutes=5)
    remote=archive(25,sample)
    local=archive(25,sample,context=True)
    def get(*a,**k):
        return Response(200,payload(remote))
    posted=[]
    def put(url,headers,json,timeout):
        posted.append(json);return Response(200)
    result=persistence.persist(local,"sasciotto/meteo-giammoro","token",
        get=get,put=put,sleep=lambda _:None,now=NOW)
    assert result["status"]=="saved"
    data=json.loads(base64.b64decode(posted[0]["content"]).decode())
    assert len(data["records"])==1
    assert "weather" in data["records"][0]


def test_missing_repo_or_token_is_rejected_without_network():
    local=archive(23,NOW)
    for repo,token in [("bad repo","secret"),("sasciotto/meteo-giammoro","")]:
        try:
            persistence.persist(local,repo,token,now=NOW)
        except ValueError:
            pass
        else:
            raise AssertionError("Must reject malformed credentials/repo")


def test_failed_remote_request_returns_unavailable_without_data_loss():
    class Fail(Exception):pass
    import requests
    def failed(*args,**kwargs):
        raise requests.Timeout("offline")
    local=archive(23,NOW)
    result=persistence.persist(local,"sasciotto/meteo-giammoro","token",
        get=failed,put=lambda *a,**k:None,sleep=lambda _:None,now=NOW)
    assert result["status"]=="unavailable"
    assert result["error_class"]=="Timeout"


def test_workflow_runs_persistence_after_regular_git_data_commit():
    from pathlib import Path
    text=Path(".github/workflows/update-weather.yml").read_text(encoding="utf-8")
    main=text.index("      - name: Salva dati aggiornati nel repository")
    ais=text.index("      - name: Recupera persistenza AIS aggregata dopo conflitti Git")
    assert ais>main
    assert "GH_TOKEN: ${{ github.token }}" in text
    assert "python ais_history_persist.py --history ais_history.json" in text
    assert "if: always() && steps.weather_data_ready.outcome == 'success'" in text[ais:ais+450]
