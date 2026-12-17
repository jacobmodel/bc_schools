"""Rank School Locator streets by where several approximate maps of a district disagree.

Each map gives every spot an elementary school. Where the maps name different schools, nobody knows the line yet: that
is where a lookup teaches the most. The district's land is sampled on a 150 m grid; a grid point is "uncertain" when the
maps that cover it do not all agree. Grid points within 250 m of an address already answered count as settled. Streets
are then picked greedily (as in locator_streets.py): each time, the street that passes within 120 m of the most
uncertain points not yet covered, until a street would add fewer than 3.

Maps are only compared, never published: one of them may be a private search hint (data/private/), so this writes only
street names.

Usage: python3 scripts/locator_disagree.py 43 MAP1 MAP2 [...]  ->  data/raw/<sd>/LOOKUP_STREETS_disagree.csv
  a MAP is a geojson (property school, or key) or a packed dist tile (dist/zealty-demo/d/e/<sd>.json)"""
from common import proj, ROOT
import csv, glob, json, re, sys
from collections import defaultdict
from pathlib import Path
import numpy as np
from shapely import STRtree, points as mkpoints
from shapely.geometry import shape, Polygon, MultiPolygon
from shapely.ops import transform, unary_union
from locator_streets import roads_index, SKIP

F = proj(4326, 3005)
GRID, NEAR, DONE_R, MIN_GAIN, HOMES_M = 150, 120, 250, 3, 400
norm = lambda s: re.sub(r"\s+", " ", re.sub(r"\b(ecole|école|elementary|community|school|the)\b", "",
                                            (s or "").lower()).replace("é", "e")).strip(" -")


def _ring(a):
    x, y, pts = a[0], a[1], [(a[0] / 1e5, a[1] / 1e5)]
    for i in range(2, len(a), 2):
        x += a[i]; y += a[i + 1]; pts.append((x / 1e5, y / 1e5))
    return pts


def _geom(g):
    if "t" not in g:
        return shape(g)
    if g["t"] == "P":
        return Polygon(_ring(g["d"][0]), [_ring(r) for r in g["d"][1:]])
    return MultiPolygon([Polygon(_ring(p[0]), [_ring(r) for r in p[1:]]) for p in g["d"]])


def load(path):
    out = []
    for f in json.load(open(path))["features"]:
        p = f["properties"]
        name = p.get("school") or p.get("School") or p.get("key")
        if name:
            out.append((transform(F, _geom(f["geometry"]).buffer(0)), norm(name)))
    return out


def label(m, pts):
    """school per point (None where the map has no area)"""
    tree = STRtree([g for g, _ in m])
    lab = [None] * len(pts)
    pi, gi = tree.query(pts, predicate="within")
    for i, j in zip(pi, gi):
        lab[i] = m[j][1]
    return lab


def main():
    sd, paths = int(sys.argv[1]), sys.argv[2:]
    maps = [load(p) for p in paths]
    land = unary_union([g for g, _ in maps[0]])
    x0, y0, x1, y1 = land.bounds
    xs, ys = np.meshgrid(np.arange(x0, x1, GRID), np.arange(y0, y1, GRID))
    pts = mkpoints(xs.ravel(), ys.ravel())
    pts = pts[[land.contains(p) for p in pts]]
    # only where people live: at least HOMES_M of local/strata/alley street within 150 m (drops parks, industry, bush)
    land_ll0 = transform(proj(3005, 4326), land)
    homes = []
    for env, fs in roads_index():
        if env.intersects(land_ll0):
            homes += [transform(F, shape(f["geometry"])) for f in fs
                      if f["properties"].get("ROAD_CLASS") in ("local", "strata", "alleyway")
                      and shape(f["geometry"]).intersects(land_ll0)]
    ht = STRtree(homes)
    def street_m(p):
        b = p.buffer(150)
        return sum(homes[int(i)].intersection(b).length for i in ht.query(b))
    n0 = len(pts)
    pts = pts[[street_m(p) >= HOMES_M for p in pts]]
    print(f"{len(pts)} of {n0} grid points have homes nearby")
    labs = [label(m, pts) for m in maps]
    unc = []
    for i, p in enumerate(pts):
        names = {l[i] for l in labs if l[i]}
        if len(names) > 1:
            unc.append(p)
    print(f"{len(pts)} grid points, {len(unc)} where the {len(maps)} maps disagree "
          f"({100 * len(unc) / len(pts):.0f}%, about {len(unc) * GRID * GRID / 1e6:.1f} km²)")
    D = ROOT / f"data/raw/{sd}"
    done = [transform(F, shape({"type": "Point", "coordinates": [x, y]}))
            for x, y, _ in json.load(open(D / "locator_points.json"))] if (D / "locator_points.json").exists() else []
    covered = set()
    if done:
        t = STRtree(unc)
        for q in done:
            covered |= set(int(i) for i in t.query(q.buffer(DONE_R)))
    print(f"{len(covered)} of them already within {DONE_R} m of an answered address")
    done_streets = set()
    for page in glob.glob(str(D / "locator/*.html")):
        s = open(page, errors="replace").read()
        m = re.search(r"associated with <strong>([^<]+)</strong>(?: in <strong>([^<]+)</strong>)?", s)
        if m:
            done_streets.add(m.group(1).lower())
    ws = D / "locator_whole_streets.csv"
    if ws.exists():
        done_streets |= {r["street"].lower() for r in csv.DictReader(open(ws))}
    # streets
    land_ll = transform(proj(3005, 4326), land)
    streets = defaultdict(list)
    for env, fs in roads_index():
        if not env.intersects(land_ll):
            continue
        for f in fs:
            nm = f["properties"].get("ROAD_NAME_FULL")
            if not nm or SKIP.search(nm) or f["properties"].get("ROAD_CLASS") in (
                    "highway", "freeway", "ramp", "lane", "trail", "pedestrian", "resource", "restricted"):
                continue
            g = shape(f["geometry"])
            if g.intersects(land_ll):
                streets[nm].append(transform(F, g))
    t = STRtree(unc)
    cand = {}
    for nm, gs in streets.items():
        if nm.lower() in done_streets:
            continue
        g = unary_union(gs).intersection(land)
        if g.is_empty:
            continue
        cov = set(int(i) for i in t.query(g, predicate="dwithin", distance=NEAR))
        if cov:
            cand[nm] = (cov, g)
    # municipality of each pick, for the user's search box
    mun = []
    mp = ROOT / "data/raw/basemap/metro/municipalities.json"
    if mp.exists():
        for f in json.load(open(mp))["features"]:
            mun.append((f["properties"].get("ADMIN_AREA_ABBREVIATION") or f["properties"].get("ADMIN_AREA_NAME"),
                        transform(F, shape(f["geometry"]))))
    picks, total = [], len(unc)
    while cand:
        nm, (cov, g) = max(cand.items(), key=lambda kv: (len(kv[1][0] - covered), -kv[1][1].length))
        gain = len(cov - covered)
        if gain < MIN_GAIN:
            break
        # the part of the street that runs through uncertain ground, and which city it is in
        part = g.intersection(unary_union([unc[i].buffer(NEAR) for i in cov - covered]))
        cities = [c for c, m in mun if m.intersection(part).length > 30] or [c for c, m in mun if m.intersects(g)]
        covered |= cov
        picks.append((nm, "/".join(sorted(set(cities))), gain, round(part.length), round(100 * len(covered) / total)))
        del cand[nm]
    out = D / "LOOKUP_STREETS_disagree.csv"
    with open(out, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["order", "street", "city", "new_uncertain_points", "uncertain_m", "settled_after_pct"])
        for i, p in enumerate(picks, 1):
            w.writerow([i, *p])
    for i, p in enumerate(picks[:30], 1):
        print(f"{i:2d}. {p[0]:26s} {p[1]:28s} +{p[2]:3d}  {p[3] / 1000:4.1f} km uncertain  -> {p[4]}% settled")
    print(f"{len(picks)} streets -> {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
