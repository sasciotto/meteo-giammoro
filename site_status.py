#!/usr/bin/env python3
"""Tiny public freshness manifest for the Pages UI.

Use this only to decide whether to fetch the full weather payload. The
manifest is not an observational source and never replaces schema validation.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path


def build(data: dict) -> dict:
    meta = data.get("meta") or {}
    stamp = meta.get("last_check_iso")
    if meta.get("schema_version") != "2.1" or not isinstance(stamp, str) or not stamp:
        raise ValueError("Cannot publish status from unverified METEO metadata")
    return {
        "schema_version": "1.0",
        "meteo_schema": "2.1",
        "meteo_stamp": stamp,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="data.json")
    parser.add_argument("--output", default="_site/status.json")
    args = parser.parse_args()
    data = json.loads(Path(args.data).read_text(encoding="utf-8"))
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(build(data), ensure_ascii=False) + "\n", encoding="utf-8")
    print("Published tiny status manifest:", output)


if __name__ == "__main__":
    main()
