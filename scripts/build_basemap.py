"""Compact vector basemap (BC open data, OGL-BC) for embedding in artifacts.
In:  data/raw/basemap/<tag>/*.json (from fetch_basemap_vectors.py)
Out: data/build/basemap_<tag>.json  {land, water, parks, roads{class:[lines]}, labels, bbox, attribution}
Usage: python3 scripts/build_basemap.py <region id of registry/regions.yaml>   (or: tag south west north east [tile])"""
import json, re, sys
from shapely.geometry import shape, box, Point, mapping
from shapely.ops import polygonize, unary_union, linemerge
from shapely import set_precision
from common import RAW, BUILD, dump_json, road_features, valid

SEA_SEEDS = [(-123.17, 49.29), (-123.25, 49.32), (-123.25, 49.15), (-122.95, 49.04), (-122.85, 49.01)]   # English Bay, outer Burrard; must be clearly at sea
ROAD_CLASSES = {"freeway": "hwy", "highway": "hwy", "ramp": "hwy", "arterial": "art", "collector": "col",
                "local": "loc", "strata": "loc", "yield": "loc", "resource": "loc", "recreation": "loc"}
LABEL_TYPES = {"Community": 1, "Mountain": 2, "Mount": 2, "Peak (2)": 2, "Bay": 3, "Inlet (3)": 3, "Point": 4,
               "Lake": 4, "Island": 3, "Provincial Park": 2, "Harbour (1)": 3, "River": 3, "Narrows": 3}


def coords(g, nd=5):
    g = set_precision(g, 10 ** -nd)
    return json.loads(json.dumps(mapping(g)["coordinates"]))


def polys(g):
    return [p for p in getattr(g, "geoms", [g]) if p.geom_type == "Polygon" and not p.is_empty]


def lines(g):
    return [l for l in getattr(g, "geoms", [g]) if l.geom_type == "LineString" and not l.is_empty]


TILE = None


def main(tag, s, w, n, e):
    src = RAW / "basemap" / tag
    L = lambda k: json.load(open(src / f"{k}.json"))["features"] if (src / f"{k}.json").exists() else []  # empty layers are not kept
    bb = box(w, s, e, n)
    coast = [shape(f["geometry"]) for f in L("coast")]
    # BC coastline data stops at the US border (49.0); keep the polygonize frame just inside it so lines cross it
    s2 = s + 0.003 if s <= 49.0 else s
    fr = box(w, s2, e, n)
    faces = list(polygonize(unary_union(coast + [fr.exterior])))
    faces = [f for f in faces if f.within(fr.buffer(1e-9))]
    from common import load_yaml, ROOT
    reg = next((r for r in load_yaml(ROOT / "registry" / "regions.yaml") if r["id"] == tag), None)
    seeds = [Point(p) for p in ((reg.get("sea_seeds") or []) if reg else SEA_SEEDS)]
    if reg and reg.get("auto_sea"):
        # sea = faces whose interior point is a Freshwater Atlas bay/channel or outside BC's outline
        sea_g = valid(shape(json.load(open(BUILD / "bc_sea_bays.json"))["geometry"]))
        bc_g = valid(shape(json.load(open(RAW / "bc_province.json"))["features"][0]["geometry"]))
        is_sea = lambda f: (lambda q: sea_g.contains(q) or not bc_g.contains(q))(f.representative_point())
        land = unary_union([f for f in faces if not is_sea(f)])
    else:
        land = unary_union([f for f in faces if not any(f.contains(p) for p in seeds)])
    if s2 > s:  # pad land that touches the frame's south edge back down to the border
        edge = land.intersection(box(w, s2, e, s2 + 1e-4))
        land = unary_union([land, edge.buffer(0).envelope.intersection(box(w, s, e, s2 + 1e-4)) if False else
                            unary_union([box(g.bounds[0], s, g.bounds[2], s2 + 1e-4) for g in getattr(edge, "geoms", [edge]) if not g.is_empty])])
    land = land.simplify(0.00004)
    water = unary_union([shape(f["geometry"]) for f in L("lakes") + L("rivers")]).intersection(bb).simplify(0.00003)
    parks = unary_union([shape(f["geometry"]) for f in L("parks")]).intersection(bb).intersection(land).simplify(0.0001)
    roads = {}
    for f in road_features([tag]):
        c = ROAD_CLASSES.get(f["properties"]["ROAD_CLASS"])
        if c and f["geom"] is not None:
            roads.setdefault(c, []).append(f["geom"])
    out_roads, tiles = {}, {}
    for c, ls in roads.items():
        merged = linemerge(unary_union(ls)).intersection(bb).simplify(0.00002 if c == "loc" else 0.00001)
        if c == "loc" and TILE:  # local streets go to grid tiles, loaded on demand when zoomed in
            for l in lines(merged):
                x, y = l.coords[0]
                tiles.setdefault(f"{int((x - w) // TILE)}_{int((y - s) // TILE)}", []).append(coords(l))
        else:
            out_roads[c] = [coords(l) for l in lines(merged)]
    labels = []
    for f in L("names"):
        p = f["properties"]
        rank = LABEL_TYPES.get(p["FEATURE_TYPE"])
        if rank and f["geometry"]:
            x, y = f["geometry"]["coordinates"][:2]
            if bb.contains(Point(x, y)):
                labels.append([round(x, 5), round(y, 5), p["GEOGRAPHICAL_NAME"], rank])
    # street-name labels along every named street: [x, y, name, screen angle, tier]
    # tier 1 = highways/arterials (shown from zoom 13), 2 = collectors (14), 3 = local streets (15, stored in tiles)
    import math
    tier_of = {"freeway": 1, "highway": 1, "arterial": 1, "collector": 2, "local": 3, "strata": 3, "yield": 3, "resource": 3, "recreation": 3}
    spacing = {1: 900, 2: 600, 3: 380}
    minlen = {1: 250, 2: 180, 3: 110}
    byname = {}
    for f in L("roads"):
        p = f["properties"]
        t = tier_of.get(p["ROAD_CLASS"])
        if t and p.get("ROAD_NAME_FULL") and f["geometry"] and not re.search(r"\b(PRIVATE|ACCESS|RAMP|EXIT|BRIDGE|CONNECTOR|PARKING|LANE)\b", p["ROAD_NAME_FULL"], re.I):
            k = (p["ROAD_NAME_FULL"], t)
            byname.setdefault(k, []).append(shape(f["geometry"]))
    nice = lambda n: " ".join(x.lower() if x[:1].isdigit() else "-".join(y.capitalize() for y in x.split("-")) for x in n.split())
    kx, ky = 111320 * math.cos(math.radians((s + n) / 2)), 110574
    road_labels, tile_labels = [], {}
    for (name, t), segs in byname.items():
        u = unary_union(segs)
        ls = [g for g in getattr(u, "geoms", [u]) if g.geom_type == "LineString"]
        if not ls:
            continue
        m = linemerge(ls) if len(ls) > 1 else ls[0]
        placed = []
        for g in sorted(lines(m), key=lambda g: -g.length):
            Lm = sum(math.hypot((b2[0] - a2[0]) * kx, (b2[1] - a2[1]) * ky) for a2, b2 in zip(g.coords, g.coords[1:]))
            if Lm < minlen[t]:
                continue
            k = max(1, int(Lm // spacing[t]))
            for i in range(k):
                fr = (i + 0.5) / k
                pt = g.interpolate(fr, normalized=True)
                if not bb.contains(pt) or any(math.hypot((pt.x - q[0]) * kx, (pt.y - q[1]) * ky) < spacing[t] * 0.6 for q in placed):
                    continue  # skip twin carriageways and crowding
                d = 8 / Lm
                a1, b1 = g.interpolate(max(0, fr - d), normalized=True), g.interpolate(min(1, fr + d), normalized=True)
                ang = math.degrees(math.atan2(-(b1.y - a1.y) * ky, (b1.x - a1.x) * kx))
                ang = ang - 180 if ang > 90 else ang + 180 if ang < -90 else ang
                rec = [round(pt.x, 5), round(pt.y, 5), nice(name), round(ang), t]
                placed.append((pt.x, pt.y))
                if TILE:
                    tile_labels.setdefault(f"{int((pt.x - w) // TILE)}_{int((pt.y - s) // TILE)}", []).append(rec)
                else:
                    road_labels.append(rec)
    out = {"bbox": [w, s, e, n],
           "land": [coords(p) for p in polys(land)],
           "water": [coords(p) for p in polys(water)],
           "parks": [[coords(p), ""] for p in polys(parks)],
           "roads": out_roads, "labels": labels, "road_labels": road_labels,
           "attribution": "Basemap: Province of BC open data — Digital Road Atlas, Freshwater Atlas, Geographical Names, BC Parks (Open Government Licence – British Columbia)"}
    if tiles:
        tdir = BUILD / f"basemap_{tag}_tiles"
        tdir.mkdir(exist_ok=True)
        for f0 in tdir.glob("*.json"):
            f0.unlink()
        keys = set(tiles) | set(tile_labels)
        for k in keys:
            dump_json({"l": tiles.get(k, []), "t": tile_labels.get(k, [])}, tdir / f"{k}.json")
        out["tile"] = TILE
        out["tiles"] = sorted(keys)
    dest = BUILD / f"basemap_{tag}.json"
    dump_json(out, dest)
    print(dest, dest.stat().st_size // 1024, "KB;", {k: len(v) for k, v in out_roads.items()}, "land", len(out["land"]),
          "water", len(out["water"]), "labels", len(labels), len(road_labels))


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) == 1:  # a region of registry/regions.yaml: its bbox, with 0.1-degree detail tiles
        from common import load_yaml, ROOT
        w, s, e, n = next(r["bbox"] for r in load_yaml(ROOT / "registry" / "regions.yaml") if r["id"] == a[0])
        TILE = 0.1
        main(a[0], s, w, n, e)
    else:  # tag south west north east [tile]
        if len(a) > 5:
            TILE = float(a[5])
        main(a[0], *map(float, a[1:5]))
