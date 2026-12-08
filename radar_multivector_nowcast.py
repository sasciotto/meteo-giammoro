#!/usr/bin/env python3
"""Experimental multivector radar nowcast: Farneback dense flow, coherent components.

Requires actual timestamped SRI observations; simulated inputs belong ONLY in tests.
No inferred motion from missing coverage; no changes to official alerts or ETA.
"""
from __future__ import annotations
import io
import math
from datetime import timedelta
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
import radar_spatial_nowcast as baseline

MIN_AREA=90
MAX_SPEED_KMH=100.0
MIN_HINDCAST_IOU=0.35
MAX_VECTOR_DRIFT_PIXELS=7.0

def dense_flow(a,b):
    if a.shape!=b.shape or a.ndim!=2:
        raise ValueError("Radar grids incompatible")
    if min(np.count_nonzero(a),np.count_nonzero(b))<baseline.MIN_ECHO_PIXELS:
        raise ValueError("Insufficient observed SRI echoes")
    aa=np.uint8(np.clip(a*255,0,255))
    bb=np.uint8(np.clip(b*255,0,255))
    return cv2.calcOpticalFlowFarneback(aa,bb,None,0.5,4,41,4,7,1.5,0)

def components(mask):
    n, labels, stats, centers=cv2.connectedComponentsWithStats(
        np.asarray(mask>0.5,dtype=np.uint8),8)
    rows=[]
    for i in range(1,n):
        if int(stats[i,cv2.CC_STAT_AREA])<MIN_AREA:continue
        rows.append({"mask":labels==i,"center":centers[i],
                     "area":int(stats[i,cv2.CC_STAT_AREA])})
    return sorted(rows,key=lambda x:-x["area"])[:14]

def shift_mask(mask,dy,dx):
    return baseline.shift_no_wrap(mask.astype(np.uint8),
                                  round(dy),round(dx)).astype(bool)

def estimate(previous,current,flow,minutes,bounds):
    h,w=current.shape
    south,west,north,east=bounds
    rows=[]
    for item in components(previous):
        values=flow[item["mask"]]
        if len(values)<40:continue
        dx,dy=[float(x) for x in np.median(values,axis=0)]
        if not math.isfinite(dx+dy):continue
        speed=baseline.metric_speed(dy,dx,minutes,bounds,h,w)
        if speed>MAX_SPEED_KMH or math.hypot(dx,dy)<0.6:continue
        moved=shift_mask(item["mask"],dy,dx)
        support=np.count_nonzero(moved&(current>0.5))/max(1,np.count_nonzero(moved))
        if support<0.44:continue
        x,y=item["center"]
        lat=north-((y+dy)+.5)*(north-south)/h
        lon=west+((x+dx)+.5)*(east-west)/w
        angle=math.degrees(math.atan2(dx*(east-west)*math.cos(math.radians(lat)),
                                      -dy*(north-south)))
        rows.append({"mask":item["mask"],"dx":dx,"dy":dy,
                     "lat":round(float(lat),5),"lon":round(float(lon),5),
                     "speed_kmh":round(float(speed),1),
                     "bearing_deg":round(float(angle%360),1),
                     "area_pixels":item["area"],"support":round(float(support),2)})
    return rows

def advect(image,fields,horizon,minutes):
    out=np.zeros_like(image)
    for row in fields:
        source=np.zeros_like(image)
        source[row["mask"]]=image[row["mask"]]
        moved=baseline.shift_no_wrap(
            source,round(row["dy"]*horizon/minutes),
            round(row["dx"]*horizon/minutes))
        keep=moved[...,3]>out[...,3]
        out[keep]=moved[keep]
    return out

def derive(frame_rows,root:Path,bounds,generated_at):
    result={"status":"unavailable","method":"farneback_component_advection_v1",
            "role":"experimental_spatial_projection_not_radar_observation",
            "forecast":[],"vectors":[],
            "note":"Flusso locale non verificabile: servono tre scansioni coerenti."}
    if len(frame_rows)<3:return result
    rows=frame_rows[-3:]
    times=[baseline.timestamp(row.get("time")) for row in rows]
    present=baseline.timestamp(generated_at)
    if any(t is None for t in times) or present is None:return result
    dt=[(times[i+1]-times[i]).total_seconds()/60 for i in (0,1)]
    if any(m<8 or m>12 for m in dt) or (present-times[-1]).total_seconds()>35*60:
        return result
    try:
        images=[baseline.rgba((root/Path(row["file"]).name).read_bytes()) for row in rows]
        if len({im.shape for im in images})!=1:raise ValueError("Different grids")
        masks=[baseline.rain_signal(im) for im in images]
        older=estimate(masks[0],masks[1],dense_flow(masks[0],masks[1]),dt[0],bounds)
        newer=estimate(masks[1],masks[2],dense_flow(masks[1],masks[2]),dt[1],bounds)
        if min(len(older),len(newer))<2:
            raise ValueError("Fewer than two observed and tracked rain areas")
        vectors=np.array([[r["dx"]/dt[1],r["dy"]/dt[1]] for r in newer])
        difference=max(np.linalg.norm(vectors[i]-vectors[j])*10
                       for i in range(len(vectors)) for j in range(i+1,len(vectors)))
        if difference<2:
            raise ValueError("Local motions not sufficiently distinct")
        hindcast=advect(images[1],newer,dt[1],dt[1])
        skill=baseline.overlap_score(baseline.rain_signal(hindcast),masks[2])
        persistence=baseline.overlap_score(masks[1],masks[2])
        if skill<MIN_HINDCAST_IOU or skill<persistence-.05:
            raise ValueError("Retrospective prediction not better than persistence")
        coherent=[]
        used=set()
        for row in newer:
            candidates=[]
            for idx,prev in enumerate(older):
                distance=math.hypot((row["lat"]-prev["lat"])*111.32,
                                    (row["lon"]-prev["lon"])*88.0)
                drift=math.hypot(row["dx"]/dt[1]-prev["dx"]/dt[0],
                                 row["dy"]/dt[1]-prev["dy"]/dt[0])*10
                if idx not in used and distance<22 and drift<MAX_VECTOR_DRIFT_PIXELS:
                    candidates.append((distance+drift,idx))
            if candidates:
                _,idx=min(candidates)
                used.add(idx)
                coherent.append(row)
        if len(coherent)<2:
            raise ValueError("Independent motions not stable across three scans")
        latest_masks=[{**row,"mask":shift_mask(row["mask"],row["dy"],row["dx"])}
                      for row in coherent]
        for horizon in baseline.HORIZONS:
            projected=advect(images[2],latest_masks,horizon,dt[1])
            visible=projected[...,3]>=100
            colored=np.zeros_like(projected)
            colored[visible,:3]=[36,157,235]
            colored[visible,3]=115
            name=f"projection-{horizon}-{int(times[-1].timestamp()*1000)}.png"
            buf=io.BytesIO()
            Image.fromarray(colored,mode="RGBA").save(buf,format="PNG",optimize=True)
            (root/name).write_bytes(buf.getvalue())
            result["forecast"].append({
                "horizon_minutes":horizon,
                "time":(times[-1]+timedelta(minutes=horizon)).isoformat().replace("+00:00","Z"),
                "file":"radar_frames/"+name,"based_on":rows[-1]["time"],
                "kind":"experimental_projection"})
        result.update({
            "status":"experimental",
            "hindcast_iou":round(float(skill),3),
            "persistence_iou":round(float(persistence),3),
            "vectors":[{k:row[k] for k in ("lat","lon","speed_kmh",
                       "bearing_deg","area_pixels","support")} for row in coherent],
            "note":"Optical flow denso Farneback con vettori per aree precipitanti. "
                   "Validazione retrospettiva su tre scansioni; nessuna crescita "
                   "o attenuazione simulata, nessuna allerta o ETA derivato."})
    except (OSError,ValueError,TypeError,cv2.error) as error:
        result["note"]="Proiezione multi-vettore non verificata: "+str(error)
    return result
