"""Read-only coverage audit; never reclassifies historical outcomes."""
import argparse
import json
from collections import Counter
from pathlib import Path

def audit(document):
    groups = {}
    for row in document.get("results", []):
        if row.get("observed_event") is not False:
            continue
        obs = row.get("observation") or {}
        horizon = str(row.get("horizon_minutes"))
        counts = groups.setdefault(horizon, Counter())
        counts["negative_rows"] += 1
        radar = obs.get("radar_fresh")
        lightning = obs.get("lightning_fresh")
        if radar is False and lightning is False:
            counts["both_flags_false"] += 1
            if obs.get("rain_1h_mm") == 0:
                counts["both_false_rain_zero"] += 1
            if row.get("outcome") == "correct":
                counts["both_false_correct"] += 1
        elif radar is True or lightning is True:
            counts["at_least_one_fresh_flag"] += 1
        else:
            counts["unknown_flags"] += 1
    return {"mode": "read_only", "updated_at": document.get("updated_at"),
            "horizons": {k: dict(v) for k, v in groups.items()},
            "note": "Historical flags do not distinguish fresh empty radar from unavailable radar. Rain freshness cannot be reconstructed. No outcomes changed."}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verification", default="verification.json")
    args = parser.parse_args()
    print(json.dumps(audit(json.loads(Path(args.verification).read_text(encoding="utf-8"))), indent=2))
