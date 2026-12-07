#!/usr/bin/env python3
"""Persist genuine radar centroid observations independently of weather-data rebases.

Optimistic GitHub Contents API updates re-merge the remote archive after SHA conflicts.
Never create radar cells or replace a newer remote archive with stale local data.
"""
from __future__ import annotations

import base64
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

import trajectory_observations as archive

API = "https://api.github.com/repos/{repo}/contents/trajectory_observations.json"
RETRIES = 4


def _validate_repo(repo):
    parts = repo.split("/")
    if len(parts) != 2 or not all(p and p.replace("-", "").replace("_", "").isalnum() for p in parts):
        raise ValueError("Invalid repository")


def _remote(get, url, headers):
    response = get(url, headers=headers, params={"ref": "main"}, timeout=12)
    if response.status_code == 404:
        return None, {}
    response.raise_for_status()
    payload = response.json()
    if payload.get("encoding") != "base64" or not payload.get("sha"):
        raise ValueError("Unexpected GitHub archive response")
    data = json.loads(base64.b64decode(payload["content"]).decode("utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("observations"), list):
        raise ValueError("Invalid remote trajectory archive")
    return payload["sha"], data


def persist(local, repo, token, get=None, put=None, sleep=None, now=None):
    _validate_repo(repo)
    if not token:
        raise ValueError("GitHub token unavailable")
    if not isinstance(local, dict) or not isinstance(local.get("observations"), list):
        raise ValueError("Invalid local trajectory archive")
    get = get or requests.get
    put = put or requests.put
    sleep = sleep or time.sleep
    now = now or datetime.now(timezone.utc)
    url = API.format(repo=repo)
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    for attempt in range(1, RETRIES + 1):
        try:
            sha, remote = _remote(get, url, headers)
            merged = archive.build(
                {}, {"observations": (remote.get("observations") or []) +
                                     local["observations"]},
                now=now, commits=[]
            )
            if remote and remote.get("observations") == merged["observations"]:
                return {"status": "already_current", "observations": len(merged["observations"])}
            body = {
                "message": "Salva osservazioni radar reali per replay storico",
                "content": base64.b64encode(
                    (json.dumps(merged, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                ).decode("ascii"),
                "branch": "main",
            }
            if sha is not None:
                body["sha"] = sha
            response = put(url, headers=headers, json=body, timeout=15)
            if response.status_code in (409, 422):
                if attempt < RETRIES:
                    sleep(attempt)
                    continue
                return {"status": "conflict", "observations": len(merged["observations"])}
            response.raise_for_status()
            return {"status": "saved", "observations": len(merged["observations"])}
        except (requests.RequestException, ValueError, KeyError, UnicodeDecodeError) as exc:
            if attempt == RETRIES:
                return {"status": "unavailable", "error_class": type(exc).__name__}
            sleep(attempt)
    return {"status": "unavailable"}


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", default="trajectory_observations.json")
    args = parser.parse_args()
    file_path = Path(args.archive)
    if not file_path.exists():
        print("Real trajectory archive missing; no separate persistence")
        return 0
    local = json.loads(file_path.read_text(encoding="utf-8"))
    result = persist(
        local, repo=os.environ.get("GITHUB_REPOSITORY", ""),
        token=os.environ.get("GH_TOKEN", ""),
    )
    print("Real trajectory archive persistence:", result["status"],
          "observations:", result.get("observations", "not verified"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
