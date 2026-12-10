"""From a saved School Locator range list (street search page), the ranges worth clicking: those where our current
West Vancouver lines cross or run along the street. A range is assigned whole to one school, so only ranges at a
crossing (and the range on either side of it, to catch where the change really is) can tell us anything new.
Usage: python3 scripts/wv_ranges.py data/raw/45/locator/<street>_ranges.html [...]"""
import json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path
from shapely.geometry import shape, Point
from shapely.ops import transform, unary_union
from pyproj import Transformer
ROOT = Path(__file__).resolve().parents[1]
F = Transformer.from_crs(4326, 26910, always_xy=True).transform
B = Transformer.from_crs(26910, 4326, always_xy=True).transform
cat = {f["properties"]["school"]: transform(F, shape(f["geometry"]).buffer(0)) for f in json.load(open(ROOT / "data/build/catchments/45.geojson"))["features"]}
names = sorted(cat)
LINES = unary_union([cat[a].boundary.intersection(cat[b].buffer(10)) for i, a in enumerate(names) for b in names[i + 1:]])
ROADS = json.load(open(ROOT / "data/raw/basemap/metro/roads.json"))["features"]
ABBR = {"RD": "Rd", "AVE": "Ave", "ST": "St", "DR": "Dr", "CRES": "Cres", "WAY": "Way", "PL": "Pl", "CRT": "Crt", "LANE": "Lane", "WYND": "Wynd"}


def parse(path):
    s = open(path, errors="replace").read()
    street = re.search(r"address ranges associated with <strong>([^<]+)</strong>", s).group(1)
    out = []
    for side in ("even", "odd"):
        blk = re.search(r'<ul class="%s">(.*?)</ul>' % side, s, re.S)
        for a, b in re.findall(r"StreetRange=(\d+)%20%2D%20(\d+)", blk.group(1) if blk else ""):
            out.append((side, int(a), int(b)))
    return street, out


def road_name(street):  # "KEITH RD" -> "Keith Rd", "21ST ST" -> "21st St"
    w = street.split()
    return " ".join([x.capitalize() if not re.match(r"^\d", x) else x.lower() for x in w[:-1]] + [ABBR.get(w[-1], w[-1].capitalize())])


def numbers_near(p, nm):
    lon, lat = B(p.x, p.y)
    u = "https://geocoder.api.gov.bc.ca/sites/near.json?" + urllib.parse.urlencode({"point": f"{lon},{lat}", "maxDistance": 200, "maxResults": 40, "outputSRS": 4326})
    d = json.load(urllib.request.urlopen(u, timeout=30)); time.sleep(1)
    ns = []
    for f in d.get("features", []):
        m = re.match(r"(?:.*--\s*)?(\d+)[A-Z]?\s+(.+?),", f["properties"].get("fullAddress", ""))
        if m and m.group(2).lower() == nm.lower():
            ns.append((Point(*F(*f["geometry"]["coordinates"])).distance(p), int(m.group(1))))
    return sorted({n for _, n in sorted(ns)[:6]})


for path in sys.argv[1:]:
    street, R = parse(path)
    nm = road_name(street)
    g = unary_union([transform(F, shape(f["geometry"])) for f in ROADS if (f["properties"].get("ROAD_NAME_FULL") or "").lower() == nm.lower()])
    if g.is_empty:
        print(f"{street}: no road named {nm} in the basemap"); continue
    x = g.intersection(LINES.buffer(15))
    pts = []
    for q in [q.centroid for q in getattr(x, "geoms", [x]) if not q.is_empty]:
        if all(q.distance(r) > 100 for r in pts):
            pts.append(q)
    pick = set()
    for p in pts:
        near = numbers_near(p, nm)
        if not near:
            continue
        lo, hi = near[0], near[-1]
        for side in ("even", "odd"):
            rs = sorted([r for r in R if r[0] == side], key=lambda r: r[1])
            pick |= {r for r in rs if not (r[2] < lo or r[1] > hi)}
            if not any(not (r[2] < lo or r[1] > hi) for r in rs):  # crossing falls between two ranges: take both
                before = [r for r in rs if r[2] < lo][-1:]; after = [r for r in rs if r[1] > hi][:1]
                pick |= set(before + after)
    print(f"\n{street}: {len(pick)} of {len(R)} ranges sit at our {len(pts)} crossing(s)")
    for side in ("even", "odd"):
        print(f"  {side}: " + ", ".join(f"{a}–{b}" for s, a, b in sorted(pick, key=lambda r: r[1]) if s == side))
