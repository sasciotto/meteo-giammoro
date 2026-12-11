#!/usr/bin/env python3
"""Conflict-resistant persistence of issued nowcast verification history.

Fetch/merge/push from an isolated Git worktree, independent of concurrent
weather JSON pushes. Never derive issuance radar metadata from future outcomes.
"""
from __future__ import annotations

import argparse
import json
import os
import time
from pathlib import Path


from calibration_history_sync import MAX_ROWS, _stamp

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
    timestamps = [
        value for value in (remote.get("updated_at"), local.get("updated_at"))
        if _stamp(value) is not None
    ]
    return {
        "schema_version": "1.0",
        "updated_at": max(timestamps, key=_stamp) if timestamps else None,
        "max_rows": MAX_ROWS,
        "rows": rows,
    }


def _git(*args, cwd=None, check=True):
    return __import__("subprocess").run(
        ["git", *args], cwd=cwd, text=True, capture_output=True,
        check=check, timeout=40,
    )


def persist(local, repo, token=None, get=None, put=None, sleep=None):
    """Retry a clean detached Git worktree to avoid conflicts with weather JSON.

    GitHub Contents GET omits file bytes above 1 MiB, so use Git itself for
    the multi-megabyte calibration archive.
    """
    import tempfile
    from pathlib import Path
    parts = repo.split("/")
    if len(parts) != 2 or not all(p and p.replace("-", "").replace("_", "").isalnum() for p in parts):
        raise ValueError("Invalid GitHub repository")
    if not isinstance(local, dict) or not isinstance(local.get("rows"), list):
        raise ValueError("Invalid local calibration history")
    if sleep is None:
        sleep = time.sleep
    with tempfile.TemporaryDirectory(prefix="meteo-replay-worktree-") as tmp:
        _git("fetch", "origin", "main")
        _git("worktree", "add", "--detach", tmp, "origin/main")
        try:
            for attempt in range(1, RETRIES + 1):
                if attempt > 1:
                    _git("fetch", "origin", "main")
                    _git("reset", "--hard", "origin/main", cwd=tmp)
                target = Path(tmp) / "calibration_history.json"
                remote = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
                merged = merge(remote, local)
                if remote and remote.get("rows") == merged["rows"]:
                    return {"status": "already_current", "rows": len(merged["rows"])}
                target.write_text(json.dumps(merged, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                _git("add", "calibration_history.json", cwd=tmp)
                _git("-c", "user.name=meteo-giammoro-bot",
                     "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                     "commit", "-m", "Conserva storico verifiche e precursori radar senza conflitti", cwd=tmp)
                pushed = _git("push", "origin", "HEAD:main", cwd=tmp, check=False)
                if pushed.returncode == 0:
                    return {"status": "saved", "rows": len(merged["rows"])}
                if attempt < RETRIES:
                    sleep(attempt)
            return {"status": "conflict", "rows": len(merged["rows"])}
        finally:
            _git("worktree", "remove", "--force", tmp, check=False)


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
