"""Experimental SRI cell evolution. No write access to operational forecasts."""
import math
from datetime import datetime

import numpy as np


def scene(values, valid, bounds, center):
    """Segment calibrated samples on the common geographic grid."""
    import cv2
    south, west, north, east = bounds
    lat, lon = center
    h, w = values.shape
    scale = 111.195 * math.cos(math.radians(lat))
    dx, dy = scale*(east-west)/w, 111.195*(north-south)/h
    x = (west-lon)*scale + (np.arange(w)+.5)*dx
    y = (north-lat)*111.195 - (np.arange(h)+.5)*dy
    radius = np.hypot(x, y[:, None])
    window = radius <= 49
    good = valid & np.isfinite(values) & (values >= 0)
    if not window.any() or not good[window].all():
        return None
    mask = (good & (values >= 2)).astype('uint8')
    n, labels, stats, centers = cv2.connectedComponentsWithStats(mask, connectivity=8)
    cells = []
    for i in range(1, n):
        left, top, width, height, count = map(int, stats[i])
        area = count*dx*dy
        if area < 2:
            continue
        cx, cy = centers[i]
        a, b = float(x[0]+cx*dx), float(y[0]-cy*dy)
        if math.hypot(a,b) > 49:
            continue
        box = np.s_[top:top+height, left:left+width]
        pixels = labels[box] == i
        if (radius[box][pixels] > 49).any():
            return None  # incomplete context for this large system
        cells.append(dict(x=a, y=b, area=area,
                          intensity=float(np.percentile(values[box][pixels], 90))))
    return cells if len(cells) <= 100 else None


def distance(a, b):
    return math.hypot(a["x"]-b["x"], a["y"]-b["y"])


def radius(c):
    return math.hypot(c["x"], c["y"])


def compass(x, y):
    return ("N","NE","E","SE","S","SO","O","NO")[int((math.degrees(math.atan2(x,y))+22.5)%360//45)]


def links(old, new):
    # Unique reciprocal neighbours only. Retain all plausible links for
    # rejecting spurious births/deaths during splits and mergers.
    edges = {(i,j): distance(a,b) for i,a in enumerate(old) for j,b in enumerate(new)
             if distance(a,b) <= 100/6}
    def unique(options):
        ranked = sorted(options)
        if len(ranked)==1:
            return ranked[0][1]
    forward = {i:unique((v,k) for (h,k),v in edges.items() if h==i) for i in range(len(old))}
    back = {j:unique((v,h) for (h,k),v in edges.items() if k==j) for j in range(len(new))}
    return ({j:i for j,i in back.items() if i is not None and forward[i]==j
             and .25 <= new[j]["area"]/old[i]["area"] <= 4},
            {i for i,j in edges}, {j for i,j in edges})


def describe(c):
    return {"distance_km":round(radius(c),1), "sector":compass(c["x"],c["y"]) if radius(c) >= 1 else "centro",
            "p90_mm_h":round(c["intensity"],2), "area_km2":round(c["area"],1)}


def evolve(frames, now):
    report = dict(mode="shadow", product="SRI", radius_km=30, status="unavailable",
                  cells=[], lost=[], times=[], forecasts_from="last_scan")
    recent = []
    for stamp, cells in reversed(frames):
        t = datetime.fromisoformat(stamp)
        if cells is None or (not recent and not 0 <= (now-t).total_seconds() <= 2100):
            break
        if recent and (recent[-1][0]-t).total_seconds()!=600:
            break
        recent.append((t,cells))
    if not recent:
        return report
    recent.reverse()
    report["times"] = [t.isoformat() for t,_ in recent]
    report["status"] = "experimental" if len(recent)>=3 else "insufficient_history"
    current = recent[-1][1]
    old = recent[-2][1] if len(recent)>=2 else []
    first = recent[-3][1] if len(recent)>=3 else []
    back, used, seen = links(old,current)
    prior, _, existed = links(first,old)
    for j,c in enumerate(current):
        if radius(c)>30:
            continue
        row = dict(**describe(c), phase="indeterminata", projections=[])
        report["cells"].append(row)
        if j not in back:
            if len(recent)>=2 and j not in seen:
                row["phase"]="nuova osservazione"
            continue
        i = back[j]
        b = old[i]
        if i not in prior:
            if len(recent)>=3 and i not in existed and radius(b)<=30:
                row["phase"]="possibile formazione"
            continue
        a = first[prior[i]]
        u,v = c["x"]-b["x"], c["y"]-b["y"]
        residual = math.hypot(u-(b["x"]-a["x"]), v-(b["y"]-a["y"]))
        row["hindcast_error_km"] = round(residual,2)
        if residual > 3:
            continue
        p,q,r = (item["intensity"] for item in (a,b,c))
        row["phase"] = ("in intensificazione" if p<q<r and r>=1.3*p else
                        "in attenuazione" if p>q>r and r<=.7*p else "senza tendenza netta")
        vx,vy = (c["x"]-a["x"])/2,(c["y"]-a["y"])/2
        speed = math.hypot(vx,vy)*6
        if speed < 6 or math.hypot(u,v)<1 or residual>math.hypot(vx,vy):
            continue
        row.update(direction=compass(vx,vy), speed_kmh=round(speed,1),
                   approach="in avvicinamento" if radius(a)-radius(c)>2 else
                   "in allontanamento" if radius(c)-radius(a)>2 else "distanza quasi invariata")
        for minutes in (15,30,60):
            x,y = c["x"]+vx*minutes/10,c["y"]+vy*minutes/10
            row["projections"].append(dict(minutes=minutes,distance_km=round(math.hypot(x,y),1)))
    report["cells"].sort(key=lambda row:row["distance_km"])
    for i,b in enumerate(old):
        if i not in used and i in prior and radius(b)<=30 and b["intensity"] <= .7*first[prior[i]]["intensity"]:
            report["lost"].append(dict(**describe(b), phase="possibile dissipazione"))
    return report
