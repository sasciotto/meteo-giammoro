#!/usr/bin/env python3
"""Conflict-resistant persistence of issued nowcast verification history.

Fetch/merge/conditional PUT on GitHub Contents API, independent of concurrent
weather JSON pushes. Never derive issuance radar metadata from future outcomes.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import time
from pathlib import Path

import requests

from calibration_history_sync import MAX_ROWS, _stamp

API = "https://api.github.com/repos/{repo}/contents/calibration_history.json"
RETRIES = 4


def merge(remote: dict, local: dict) -> dict:
    by_key = {}
    for source in (remote, local):
        if not isinstance(source, dict) or not isinstance(source.get("rows", []), list):
            raise ValueError("Invalid archive")
        for row in source.get("rows", []):
            if not isinstance(row, dict):
                continue
            key, issued = row.get("key"), _stamp(row.get("issued_at"))
            if not isinstance(key, str) or not key or issued is None:
                continue
            original = by_key.get(key)
            if original is None:
                by_key[key] = row
            elif (row.get("issuance_context") or {}).get("source") == "issuance_only" and not (
                (original.get("issuance_context") or {}).get("source") == "issuance_only"
            ):
                by_key[key] = {**original, "issuance_context": row["issuance_context"]}
    rows = sorted(by_key.values(), key=lambda r: (_stamp(r["issued_at"]), r["key"]))[-MAX_ROWS:]
    return {"schema_version": "1.0", "max_rows": MAX_ROWS, "rows": rows}


def persist(local, repo, token, get=None, put=None, sleep=None):
    parts = repo.split("/")
    if len(parts) != 2 or not all(p and p.replace("-", "").replace("_", "").isalnum() for p in parts):
        raise ValueError("Invalid GitHub repository")
    if not token:
        raise ValueError("Missing GitHub token")
    get, put, sleep = get or requests.get, put or requests.put, sleep or time.sleep
    url = API.format(repo=repo)
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    for attempt in range(1, RETRIES + 1):
        try:
            response = get(url, headers=headers, params={"ref": "main"}, timeout=12)
            if response.status_code == 404:
                sha, remote = None, {}
            else:
                response.raise_for_status()
                payload = response.json()
                if payload.get("encoding") != "base64" or not payload.get("sha"):
                    raise ValueError("Unexpected GitHub Contents response")
                sha = payload["sha"]
                remote = json.loads(base64.b64decode(payload["content"]).decode("utf-8"))
            merged = merge(remote, local)
            if remote and remote.get("rows") == merged["rows"]:
                return {"status": "already_current", "rows": len(merged["rows"])}
            body = {
                "message": "Conserva storico verifiche e precursori radar senza conflitti",
                "content": base64.b64encode(
                    (json.dumps(merged, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
                ).decode("ascii"),
                "branch": "main",
            }
            if sha is not None:
                body["sha"] = sha
            response = put(url, headers=headers, json=body, timeout=20)
            if response.status_code in (409, 422):
                if attempt < RETRIES:
                    sleep(attempt)
                    continue
                return {"status": "conflict", "rows": len(merged["rows"])}
            response.raise_for_status()
            return {"status": "saved", "rows": len(merged["rows"])}
        except (requests.RequestException, ValueError, KeyError, UnicodeDecodeError) as exc:
            if attempt == RETRIES:
                return {"status": "unavailable", "error_class": type(exc).__name__}
            sleep(attempt)
    return {"status": "unavailable"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", default="calibration_history.json")
    args = parser.parse_args()
    file_path = Path(args.history)
    if not file_path.exists():
        print("Calibration history missing: no separate persistence")
        return 0
    local = json.loads(file_path.read_text(encoding="utf-8"))
    result = persist(local, os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("GH_TOKEN", ""))
    print("Calibration history persistence:", result["status"], result.get("rows", "unknown"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
