"""West Vancouver: choose addresses for a person to check in the district's School Locator (it is behind a CAPTCHA,
so lookups are by hand), learn from the answers, and choose the next batch.

Round 1 (no answers yet): one address per shared boundary, on the side we predict, at the stretch of line farthest
  from any road (where the 2018 hand trace was guesswork), as close to the line as a real address allows.
Later rounds: for each answer that disagrees with our map, bisect: the next address sits halfway between the
  disagreeing address and the nearest agreeing one across the line, until the gap is about one lot (~40 m).
Answers live in data/raw/45/locator_answers.csv (address, elementary, secondary), typed in from the locator.
Usage: python3 scripts/wv_probe.py N   -> writes batch N's addresses to data/raw/45/probe_batch_N.csv"""
import csv, json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path
from shapely.geometry import shape, Point
from shapely.ops import transform
from shapely.strtree import STRtree
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
F = Transformer.from_crs(4326, 26910, always_xy=True).transform
B = Transformer.from_crs(26910, 4326, always_xy=True).transform
cat = {f["properties"]["school"]: transform(F, shape(f["geometry"]).buffer(0)) for f in json.load(open(ROOT / "data/build/catchments/45.geojson"))["features"]}
roads = [transform(F, shape(f["geometry"])) for f in json.load(open(ROOT / "data/raw/basemap/metro/roads.json"))["features"]]
tree = STRtree(roads)


def sites_near(p, radius=150):
    lon, lat = B(p.x, p.y)
    u = "https://geocoder.api.gov.bc.ca/sites/near.json?" + urllib.parse.urlencode(
        {"point": f"{lon},{lat}", "maxDistance": radius, "maxResults": 40, "outputSRS": 4326})
    d = json.load(urllib.request.urlopen(u, timeout=30)); time.sleep(1)  # public BC service: gently
    out = {}
    for f in d.get("features", []):
        a = re.sub(r"^.*?--\s*", "", f["properties"].get("fullAddress", "")).split(",")[0].strip()
        if not re.match(r"^\d+[A-Z]?\s", a):
            continue
        q = Point(*F(*f["geometry"]["coordinates"]))
        out.setdefault(a, q)
    return out


def school_at(q):
    return next((s for s, g in cat.items() if g.contains(q)), None)


def round1():
    rows = []
    names = sorted(cat)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            line = cat[a].boundary.intersection(cat[b].buffer(10))
            if line.length < 150:
                continue
            spots = [line.interpolate(t) for t in range(0, int(line.length), 40)]
            spots.sort(key=lambda p: -p.distance(roads[tree.nearest(p)]))
            for p in spots[:3]:  # the three most road-less stretches, until one has an address near the line
                cands = [(cat[b].distance(q) + cat[a].distance(q), ad, q) for ad, q in sites_near(p).items()]
                cands = [c for c in cands if c[0] < 120]
                if cands:
                    _, ad, q = min(cands)
                    side = school_at(q)
                    rows.append({"address": ad, "map_says": side or "?", "boundary": f"{a} / {b}",
                                 "metres_from_line": round(min(cat[a].exterior.distance(q) if a != side else 1e9, cat[b].exterior.distance(q) if b != side else 1e9, key=lambda v: v)) if side else "",
                                 "lon": round(B(q.x, q.y)[0], 6), "lat": round(B(q.x, q.y)[1], 6)})
                    break
    return rows


if __name__ == "__main__":
    n = int(sys.argv[1])
    rows = round1() if n == 1 else []
    out = ROOT / f"data/raw/45/probe_batch_{n}.csv"
    with open(out, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["address", "map_says", "boundary", "metres_from_line", "lon", "lat"]); w.writeheader(); w.writerows(rows)
    print(f"{len(rows)} addresses -> {out}")
    for r in rows:
        print(f"  {r['address']:<26} map says {r['map_says']:<32} ({r['boundary']})")
