"""Make approximate (nearest-school) areas follow streets, without changing which school is nearest.

A nearest-school split (Voronoi) draws straight lines that cut across blocks. Here, district by district and level by
level, the land the approximate areas cover is cut into pieces whose edges already exist on the ground, and each piece
goes whole to the school whose straight-line area holds most of it:

  1. middle / secondary / French immersion, where the district has a drawn (official or traced) elementary map: its
     elementary catchments are the pieces, so lines run along the district's own elementary boundaries;
  2. everywhere else (and for the rest of the land): city blocks, cut by the BC Digital Road Atlas, so lines run
     along streets. Where there are no roads, the pieces are large and the old line mostly stays.

A school's own block always stays with it. Areas drawn by the district, or from its School Locator ("located"), are
not touched. Rewrites, in place, the build files the app reads (run after province.py, build_levels.py,
build_voronoi.py and province.py --french; idempotent).

Usage: python3 scripts/snap_approx.py [sd ...]"""
import json, sys
from collections import defaultdict
import shapely
from shapely.geometry import shape, mapping, Point
from shapely.ops import unary_union, polygonize
from common import BUILD, ROOT, load_yaml, road_features, dump_json, polys

NOTE = {"elementary": " Lines follow the district's elementary catchments (each one goes to the nearest school).",
        "streets": " Lines follow streets (each block goes to the school nearest most of it)."}
TINY = 1e-9   # deg^2, about 10 m2


def elementary_file(sd, reg):
    p = BUILD / "catchments" / f"{sd}.prov.geojson"
    if p.exists():
        return p
    q = reg.get(sd, {}).get("quality")
    return BUILD / "catchments" / (f"{sd}.geojson" if q in ("official", "traced", "located") else f"{sd}.voronoi.geojson")


def drawn_elementary(sd, reg):
    p = elementary_file(sd, reg)
    if not p.exists():
        return []
    return [shape(f["geometry"]).buffer(0) for f in json.load(open(p))["features"]
            if f["properties"].get("quality") in ("official", "traced")]


def blocks(region):
    """The region cut by roads: polygons covering it exactly."""
    x0, y0, x1, y1 = region.bounds
    lines = [f["geom"] for f in road_features(bbox=(x0, y0, x1, y1)) if f["geom"] is not None]
    lines = [g for g in lines if g.intersects(region)]
    if not lines:
        return [region]
    net = unary_union(lines + [region.boundary])
    out = []
    for p in polygonize(net):
        if region.contains(p.representative_point()):
            out.append(p)
    rest = region.difference(unary_union(out)) if out else region   # slivers the faces miss
    out += [q for q in getattr(rest, "geoms", [rest]) if q.area > TINY]
    return out


def snap(feats, elem):
    """feats: approximate features of one district and level. Returns (geoms, method) or None if nothing to do."""
    G = [shape(f["geometry"]).buffer(0) for f in feats]
    U = unary_union(G)
    if U.is_empty:
        return None
    shapely.prepare(G)
    pieces, method = [], "streets"
    rest = U
    if elem:
        E = unary_union(elem)
        for e in elem:
            p = e.intersection(U)
            if p.area > TINY:
                pieces.append(p)
        rest = U.difference(E)
        if pieces:
            method = "elementary"
    if rest.area > TINY:
        pieces += blocks(rest)
    owner = []
    for p in pieces:
        best = max(range(len(G)), key=lambda i: G[i].intersection(p).area if G[i].intersects(p) else 0)
        owner.append(best)
    # each school keeps the piece its site is on
    for i, f in enumerate(feats):
        lat, lon = f["properties"].get("lat"), f["properties"].get("lon")
        if lat is None:
            continue
        pt = Point(lon, lat)
        for k, p in enumerate(pieces):
            if p.buffer(1e-7).contains(pt):
                owner[k] = i
                break
    by = defaultdict(list)
    for k, i in enumerate(owner):
        by[i].append(pieces[k])
    out = []
    for i in range(len(G)):
        g = unary_union(by[i]).buffer(0) if by[i] else None
        out.append(polys(g) if g is not None and not g.is_empty else G[i])
    return out, method


def process(path, level, reg, only):
    d = json.load(open(path))
    groups = defaultdict(list)
    for f in d["features"]:
        pp = f["properties"]
        if pp.get("quality") == "approximate" and not pp.get("snap"):
            groups[pp.get("sd")].append(f)
    n = 0
    for sd, fs in groups.items():
        if only and sd not in only or len(fs) < 2:
            continue
        elem = drawn_elementary(sd, reg) if level != "elementary" else []
        r = snap(fs, elem)
        if not r:
            continue
        gs, method = r
        for f, g in zip(fs, gs):
            f["geometry"] = mapping(g.simplify(0.00006, preserve_topology=True))
            f["properties"]["snap"] = method
            f["properties"]["note"] = (f["properties"].get("note") or "").rstrip() + NOTE[method]
        n += len(fs)
        print(f"  {path.name}: SD{sd} {len(fs)} areas by {method}", flush=True)
    if n:
        dump_json(d, path)
    return n


def main(only):
    reg = {e["sd"]: e for e in load_yaml(ROOT / "registry" / "districts.yaml")}
    files = [(p, "elementary") for p in sorted((BUILD / "catchments").glob("*.prov.geojson")) + sorted((BUILD / "catchments").glob("*.voronoi.geojson"))]
    for lv in ("middle", "secondary", "french"):
        files += [(p, lv) for p in [BUILD / "levels" / f"{lv}.geojson"] + sorted((BUILD / "levels").glob(f"{lv}.*.geojson")) if p.exists()]
    tot = 0
    for p, lv in files:
        tot += process(p, lv, reg, only)
    print(f"snap_approx: {tot} approximate areas now follow streets or elementary lines")


if __name__ == "__main__":
    main({int(a) for a in sys.argv[1:]})
