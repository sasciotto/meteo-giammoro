"""Experimental SRI cell evolution. No write access to operational forecasts."""
import math
from datetime import datetime

import numpy as np


class Scan(list):
    missing = ()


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
    if not window.any() or not good[radius <= 3].all():
        return None
    directions = ((np.degrees(np.arctan2(x, y[:,None]))+22.5)%360//45).astype(int)
    names = ("N","NE","E","SE","S","SO","O","NO")
    missing = {names[k] for k in np.unique(directions[window & ~good])}
    if len(missing)==8:
        return None
    mask = (good & (values >= 2)).astype('uint8')
    n, labels, stats, centers = cv2.connectedComponentsWithStats(mask, connectivity=8)
    cells = Scan()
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
            missing.update(names[k] for k in np.unique(directions[box][pixels]))
            continue
        cells.append(dict(x=a, y=b, area=area,
                          intensity=float(np.percentile(values[box][pixels], 90))))
    cells.missing = tuple(sorted(missing))
    return cells if len(cells) <= 100 else None


def distance(a, b):
    return math.hypot(a["x"]-b["x"], a["y"]-b["y"])


def radius(c):
    return math.hypot(c["x"], c["y"])


def compass(x, y):
    return ("N","NE","E","SE","S","SO","O","NO")[int((math.degrees(math.atan2(x,y))+22.5)%360//45)]


def links(old, new, minutes=10):
    # Unique reciprocal neighbours only. Retain all plausible links for
    # rejecting spurious births/deaths during splits and mergers.
    edges = {(i,j): distance(a,b) for i,a in enumerate(old) for j,b in enumerate(new)
             if distance(a,b) <= 100*minutes/60}
    def unique(options):
        ranked = sorted(options)
        if len(ranked)==1:
            return ranked[0][1]
    forward = {i:unique((v,k) for (h,k),v in edges.items() if h==i) for i in range(len(old))}
    back = {j:unique((v,h) for (h,k),v in edges.items() if k==j) for j in range(len(new))}
    ambiguous = {j for i,j in edges if forward[i] is None or back[j] is None}
    return ({j:i for j,i in back.items() if i is not None and forward[i]==j
             and .25 <= new[j]["area"]/old[i]["area"] <= 4},
            {i for i,j in edges}, {j for i,j in edges}, ambiguous)


def describe(c):
    return {"east_km":round(c["x"],2), "north_km":round(c["y"],2), "distance_km":round(radius(c),1), "sector":compass(c["x"],c["y"]) if radius(c) >= 1 else "centro",
            "p90_mm_h":round(c["intensity"],2), "area_km2":round(c["area"],1)}


def evolve(frames, now):
    report = dict(mode="shadow", product="SRI", radius_km=30, status="unavailable",
                  cells=[], lost=[], times=[], forecasts_from="last_scan")
    recent = []
    for stamp, cells in reversed(frames):
        t = datetime.fromisoformat(stamp)
        if cells is None or (not recent and not 0 <= (now-t).total_seconds() <= 2100):
            break
        if recent and (recent[-1][0]-t).total_seconds() not in (300,600,900):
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
    missing = set().union(*(getattr(scan,"missing",()) for _,scan in recent[-3:]))
    report["excluded_sectors"] = sorted(missing)
    report["version"] = "5.1"
    def gap(i):
        return (recent[-i][0]-recent[-i-1][0]).total_seconds()/60 if len(recent)>i else 10
    dt, prev = gap(1), gap(2)
    back, used, seen, ambiguous = links(old,current,dt)
    prior, _, existed, _ = links(first,old,prev)
    report["ambiguous_count"] = len(ambiguous)
    for j,c in enumerate(current):
        if radius(c)>30 or compass(c["x"],c["y"]) in missing:
            continue
        row = dict(**describe(c), phase="indeterminata", projections=[])
        report["cells"].append(row)
        if j in ambiguous:
            row["phase"]="associazione multipla incerta"
            continue
        if j not in back:
            if len(recent)>=2 and j not in seen and not missing and dt<=10:
                row["phase"]="nuova osservazione"
            continue
        i = back[j]
        b = old[i]
        if i not in prior:
            if len(recent)>=3 and i not in existed and radius(b)<=30 and not missing and prev<=10:
                row["phase"]="possibile formazione"
            continue
        a = first[prior[i]]
        u,v = c["x"]-b["x"], c["y"]-b["y"]
        if any(compass(z["x"],z["y"]) in missing for z in (a,b)):
            continue
        residual = math.hypot(u-(b["x"]-a["x"])*dt/prev, v-(b["y"]-a["y"])*dt/prev)
        row["hindcast_error_km"] = round(residual,2)
        if residual > 3:
            continue
        p,q,r = (item["intensity"] for item in (a,b,c))
        row["phase"] = ("in intensificazione" if p<q<r and r>=1.3*p else
                        "in attenuazione" if p>q>r and r<=.7*p else "senza tendenza netta")
        vx,vy = (c["x"]-a["x"])*10/(dt+prev),(c["y"]-a["y"])*10/(dt+prev)
        speed = math.hypot(vx,vy)*6
        if speed < 6 or math.hypot(u,v)<1 or residual>math.hypot(vx,vy)*dt/10:
            continue
        row.update(direction=compass(vx,vy), speed_kmh=round(speed,1),
                   approach="in avvicinamento" if radius(a)-radius(c)>2 else
                   "in allontanamento" if radius(c)-radius(a)>2 else "distanza quasi invariata")
        for minutes in (15,30,60):
            x,y = c["x"]+vx*minutes/10,c["y"]+vy*minutes/10
            row["projections"].append(dict(minutes=minutes,east_km=round(x,2),north_km=round(y,2),
                                             spread_km=round(1+max(.5,residual)*minutes/dt,1),distance_km=round(math.hypot(x,y),1)))
    report["cells"].sort(key=lambda row:row["distance_km"])
    for i,b in enumerate(old):
        if not missing and dt<=10 and i not in used and i in prior and radius(b)<=30 and b["intensity"] <= .7*first[prior[i]]["intensity"]:
            report["lost"].append(dict(**describe(b), phase="possibile dissipazione"))
    return report
