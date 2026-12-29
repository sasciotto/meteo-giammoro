"""Append one distinct shadow forecast per scan. Score only subsequent observations."""
import json
from datetime import datetime, timezone, timedelta
from pathlib import Path


def update(rows, report, issued):
    if not report.get("times") or report.get("version") != "5.1":
        return rows
    at = report["times"][-1]
    if any(row["at"] == at for row in rows):
        return rows
    now = datetime.fromisoformat(at)
    if rows and now <= datetime.fromisoformat(rows[-1]["at"]):
        return rows
    cells = report["cells"]
    for row in reversed(rows):
        dt = (now-datetime.fromisoformat(row["at"])).total_seconds()/60
        if dt > 65:
            break
        if datetime.fromisoformat(row["issued"]) >= now or report["excluded_sectors"]:
            continue
        for prediction in row["predictions"]:
            if abs(dt-prediction["minutes"]) > 2.5 or "observed_at" in prediction:
                continue
            prediction["observed_at"] = at
            prediction["observed_within_5km"] = any(c["distance_km"]<=5 for c in cells)
    predictions = []
    # Only assess the positive forecast of a centroid within 5 km, never
    # infer a negative from a missing track or from partial coverage.
    for minutes in (15,30,60):
        if any(p["minutes"]==minutes and p["distance_km"]<=5
               for c in cells for p in c["projections"]) and issued < now+timedelta(minutes=minutes):
            predictions.append({"minutes":minutes})
    return rows+[dict(at=at, issued=issued.isoformat(), predictions=predictions,
                      cells=cells, lost=report["lost"], excluded=report["excluded_sectors"])]


def summarize(rows):
    results = {}
    for h in (15,30,60):
        selected = [p for r in rows for p in r["predictions"] if p["minutes"]==h]
        checked = [p for p in selected if "observed_at" in p]
        hits = sum(p["observed_within_5km"] for p in checked)
        results[h] = dict(issued=len(selected), verified=len(checked), hits=hits,
                          false_alarms=len(checked)-hits,
                          precision=round(hits/len(checked),3) if checked else None)
    return dict(mode="shadow", scans=len(rows), by_minutes=results,
                target="Almeno un centro SRI entro 5 km, tolleranza 2.5 minuti. Solo previsioni positive.")


if __name__ == "__main__":
    path = Path("v51_history.json")
    rows = json.loads(path.read_text()) if path.exists() else []
    report = json.loads(Path("_site/radar_frames/frames.json").read_text())["nowcast_v5"]
    rows = update(rows,report,datetime.now(timezone.utc))
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(rows,ensure_ascii=False)+"\n")
    temp.replace(path)
    Path("_site/diagnostics/v51.json").write_text(json.dumps(summarize(rows),indent=2))
    print("V5.1 archive",len(rows))
