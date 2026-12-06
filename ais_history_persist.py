#!/usr/bin/env python3
"""Commit AIS *aggregate* history after meteorological-data push conflicts.

Optimistic GitHub Contents API update merges current remote and local samples
before each conditional write. A concurrent Git push cannot silently erase
new valid AIS model-context records. No vessel tracks/names/MMSI are uploaded.
"""
from __future__ import annotations

import base64
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

import ais_history_update as history

API = "https://api.github.com/repos/{repo}/contents/ais_history.json"
COMMIT_MESSAGE = "Salva storico AIS aggregato dopo ciclo meteo"
RETRIES = 4


def _validate_repo(repo):
    parts = repo.split("/")
    if len(parts) != 2 or not all(p and p.replace("-", "").replace("_", "").isalnum() for p in parts):
        raise ValueError("Invalid GitHub repository")


def _remote(get, url, headers):
    response = get(url, headers=headers, params={"ref": "main"}, timeout=12)
    if response.status_code == 404:
        return None, {}
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or payload.get("encoding") != "base64":
        raise ValueError("Unexpected GitHub Contents API response")
    raw = base64.b64decode(payload["content"])
    result = json.loads(raw.decode("utf-8"))
    if not isinstance(result, dict):
        raise ValueError("Invalid AIS archive")
    return payload["sha"], result


def _merge(remote, local, now):
    if not isinstance(local, dict) or not isinstance(local.get("records"), list):
        raise ValueError("Invalid local AIS archive")
    if remote and not isinstance(remote.get("records"), list):
        raise ValueError("Invalid remote AIS archive")
    rows = (remote.get("records") or []) + local["records"] if remote else local["records"]
    return history.update({"records": rows}, None, now=now)


def persist(local_archive, repo, token, get=None, put=None, sleep=None, now=None):
    """Retry SHA conflicts without overwriting newer remotely stored samples."""
    _validate_repo(repo)
    if not token:
        raise ValueError("GitHub token unavailable")
    now = now or datetime.now(timezone.utc)
    get = get or requests.get
    put = put or requests.put
    sleep = sleep or time.sleep
    url = API.format(repo=repo)
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    for attempt in range(1, RETRIES + 1):
        try:
            sha, remote = _remote(get, url, headers)
            merged = _merge(remote, local_archive, now)
            # Comparison is content-based so repeated scheduled cycles do not
            # create commits just to update the archive metadata timestamp.
            if remote and remote.get("records") == merged["records"]:
                return {"status": "already_current", "records": len(merged["records"])}
            body = {
                "message": COMMIT_MESSAGE,
                "content": base64.b64encode(
                    (json.dumps(merged, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                ).decode("ascii"),
                "branch": "main",
            }
            if sha is not None:
                body["sha"] = sha
            response = put(url, headers=headers, json=body, timeout=15)
            if response.status_code in (409, 422):
                # Someone advanced main: re-read and re-merge all new samples.
                if attempt < RETRIES:
                    sleep(attempt)
                    continue
                return {"status": "conflict", "records": len(merged["records"])}
            response.raise_for_status()
            return {"status": "saved", "records": len(merged["records"])}
        except (requests.RequestException, KeyError, ValueError, UnicodeDecodeError) as exc:
            if attempt == RETRIES:
                return {"status": "unavailable", "error_class": type(exc).__name__}
            sleep(attempt)
    return {"status": "unavailable"}


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", default="ais_history.json")
    args = parser.parse_args()
    file_path = Path(args.history)
    if not file_path.exists():
        print("AIS archive not present: no separate persistence")
        return 0
    local = json.loads(file_path.read_text(encoding="utf-8"))
    result = persist(
        local, repo=os.environ.get("GITHUB_REPOSITORY", ""),
        token=os.environ.get("GH_TOKEN", ""),
    )
    print("AIS aggregate persistence:", result["status"],
          "samples:", result.get("records", "not verified"),
          "error class:", result.get("error_class", "none"))
    # Meto weather workflows should never fail because optional AIS history failed.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
