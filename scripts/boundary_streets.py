"""For each catchment, the named streets that run along its boundary, with a label point and angle.
Used by build_demo.py -> catchments.json properties.edges = [[name, lon, lat, angle_deg], ...]."""
import json, math, re
JUNK = re.compile(r"\b(ACCESS|BRIDGE|RAMP|EXIT|ONRAMP|OFFRAMP|OVERPASS|UNDERPASS|TUNNEL|CONNECTOR|PARKING|LOT|PRIVATE|DRIVEWAY|FSR)\b", re.I)
import shapely
from shapely.geometry import shape, LineString, box
from shapely.strtree import STRtree
from shapely.ops import unary_union, linemerge
from common import road_features, road_tags

SKIP = {"trail", "alleyway", "lane", "driveway", "water", "ferry", "pedestrian", "service", "restricted"}
BUF_M, MIN_LEN_M, MAX_LABELS = 22, 140, 10
GAP_STEP_M, NEAR_MAX_M, REPEAT_M, MIN_SEP_M = 250, 300, 700, 130  # boundary stretches without a street: nearest street within 170 m


def nice(n):
    return " ".join(w.lower() if w[:1].isdigit() else "-".join(x.capitalize() for x in w.split("-")) for w in n.split())


def load_roads():
    geoms, names = [], []
    seen = set()
    for f in road_features([t for t in road_tags() if t != "northshore"]):
        fid = f.get("id")
        if fid in seen:
            continue  # regions overlap at their edges
        seen.add(fid)
        p = f["properties"]
        if p["ROAD_CLASS"] in SKIP or not p.get("ROAD_NAME_FULL") or f["geom"] is None or JUNK.search(p["ROAD_NAME_FULL"]):
            continue
        geoms.append(f["geom"]); names.append(nice(p["ROAD_NAME_FULL"]))
    return geoms, names, STRtree(geoms)


def edges_for(geom, roads):
    geoms, names, tree = roads
    lat = geom.representative_point().y
    kx = 111320 * math.cos(math.radians(lat)); ky = 110574
    buf = geom.boundary.buffer(BUF_M / ky)
    by = {}
    for i in tree.query(buf, predicate="intersects"):  # bbox of a boundary buffer covers the whole interior: test the real shape
        part = geoms[i].intersection(buf)
        if not part.is_empty:
            by.setdefault(names[i], []).append(part)
    out = []
    for name, parts in by.items():
        u = unary_union(parts)
        lines = [g for g in getattr(u, "geoms", [u]) if g.geom_type == "LineString"]
        if not lines:
            continue
        m = linemerge(lines) if len(lines) > 1 else lines[0]
        pieces = [g for g in getattr(m, "geoms", [m]) if g.geom_type == "LineString"]
        plen = lambda g: sum(math.hypot((b[0] - a[0]) * kx, (b[1] - a[1]) * ky) for a, b in zip(g.coords, g.coords[1:]))
        pieces = sorted(((plen(g), g) for g in pieces), key=lambda t: -t[0])
        for L, g in pieces:
            if L < MIN_LEN_M:
                break
            k = max(1, int(L // REPEAT_M))  # long boundary streets get a label every ~700 m
            for i in range(k):
                fr = (i + 0.5) / k
                mid = g.interpolate(fr, normalized=True)
                d = min(0.05, 40 / L)
                a = g.interpolate(max(0, fr - d), normalized=True); b = g.interpolate(min(1, fr + d), normalized=True)
                ang = math.degrees(math.atan2(-(b.y - a.y) * ky, (b.x - a.x) * kx))  # screen angle (y down)
                if ang > 90: ang -= 180
                if ang < -90: ang += 180
                out.append([name, round(mid.x, 5), round(mid.y, 5), round(ang), round(L / k)])
    out.sort(key=lambda r: -r[4])
    sep = lambda r, k: math.hypot((k[1] - r[1]) * kx, (k[2] - r[2]) * ky)
    kept = []  # divided roads give parallel pieces: one label per name within 350 m; any two labels >= 130 m apart
    for r in out:
        if not any((k[0] == r[0] and sep(r, k) < 350) or sep(r, k) < MIN_SEP_M for k in kept):
            kept.append(r)
    # stretches of boundary with no street on them (back lanes, creeks, lot lines): label the nearest named street
    from shapely.geometry import Point
    from shapely.ops import nearest_points
    labelled = [g for n_, pcs in by.items() for g in pcs]
    lab_union = unary_union(labelled).buffer(40 / ky) if labelled else None
    if lab_union is not None:
        shapely.prepare(lab_union)
    rings = [geom.boundary] if geom.boundary.geom_type == "LineString" else list(geom.boundary.geoms)
    extra = []
    for ring in rings:
        L = ring.length * ky  # rough metres (fine for spacing)
        n = int(L // GAP_STEP_M)
        for i in range(n):
            mid = ring.interpolate((i + 0.5) / n, normalized=True)
            if lab_union is not None and lab_union.contains(mid):
                continue
            r = NEAR_MAX_M / ky  # the box is the circle's bbox, which is what the tree tests
            near = [j for j in tree.query(box(mid.x - r, mid.y - r, mid.x + r, mid.y + r))]
            best = None
            for j in near:
                d = geoms[j].distance(mid)
                dm = math.hypot(*(lambda p: ((p[0].x - p[1].x) * kx, (p[0].y - p[1].y) * ky))(nearest_points(mid, geoms[j])))
                if dm <= NEAR_MAX_M and (best is None or dm < best[0]):
                    best = (dm, j)
            if not best:
                continue
            j = best[1]; name = names[j]; g = geoms[j]
            at = nearest_points(mid, g)[1]
            if any((k[0] == name and math.hypot((k[1] - at.x) * kx, (k[2] - at.y) * ky) < 400)
                   or math.hypot((k[1] - at.x) * kx, (k[2] - at.y) * ky) < MIN_SEP_M for k in kept + extra):
                continue
            pos = g.project(at, normalized=True)
            a = g.interpolate(max(0, pos - 0.05), normalized=True); b = g.interpolate(min(1, pos + 0.05), normalized=True)
            ang = math.degrees(math.atan2(-(b.y - a.y) * ky, (b.x - a.x) * kx))
            ang = ang - 180 if ang > 90 else ang + 180 if ang < -90 else ang
            extra.append([name, round(at.x, 5), round(at.y, 5), round(ang), 0, 1])
    return [r[:4] + [0] for r in kept] + [r[:4] + [1] for r in extra]
