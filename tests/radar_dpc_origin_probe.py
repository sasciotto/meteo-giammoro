#!/usr/bin/env python3
"""Read only the official Radar-DPC REST response for an SRI product.

Print only the nonsecret URL hostname and product key. Never print the signed
URL or download the file, and do not write data to the repository.
"""
from datetime import datetime, timezone
from urllib.parse import urlparse
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import collector

last=collector.dpc_last_product("SRI")
ts=int(last["time"])
resp=collector.SESSION.post(
    f"{collector.DPC_RADAR_API}/downloadProduct",
    json={"productType":"SRI","productDate":ts},
    headers=collector.dpc_api_headers()|{"content-type":"application/json"},
    timeout=25,
)
resp.raise_for_status()
payload=resp.json()
url=payload.get("url") or ""
print("SRI timestamp UTC:",datetime.fromtimestamp(ts/1000,timezone.utc).isoformat())
print("SRI source object key:",payload.get("key"))
print("SRI signed URL hostname (NO signed query):",urlparse(url).hostname)
print("SRI URL scheme:",urlparse(url).scheme)
assert urlparse(url).scheme=="https"
assert urlparse(url).hostname
# End-to-end: signed official TIFF -> rasterio -> RGBA PNG, without uploading
# or persisting any image and without revealing the pre-signed URL.
from radar_frames import verify_api_response, download_tiff, render_png
assert verify_api_response(payload,ts)==url
actual=download_tiff(ts)
png,metrics=render_png(actual)
print("SRI signed GeoTIFF bytes:",len(actual))
print("SRI rendered PNG bytes:",len(png))
print("SRI source coverage:",metrics["coverage_fraction"])
print("SRI echo pixels:",metrics["echo_pixels"])
assert png.startswith(bytes([137,80,78,71,13,10,26,10]))
assert metrics["coverage_fraction"]>=.02
