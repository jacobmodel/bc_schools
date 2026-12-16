"""West Vancouver: the streets to look up in the district's School Locator, most informative first.
A street matters if it runs along or crosses one of our current lines between two elementary catchments.
Score = metres of street within 60 m of a line (running along a line is the most ambiguous), plus a bonus for each
line it crosses. Writes data/raw/45/locator_streets.csv."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import proj, ROOT
import csv, json, re
from collections import defaultdict
from pathlib import Path
from shapely.geometry import shape
from shapely.ops import transform, unary_union
F = proj(4326, 26910)
cat = {f["properties"]["school"]: transform(F, shape(f["geometry"]).buffer(0)) for f in json.load(open(ROOT / "data/build/catchments/45.geojson"))["features"]}
short = lambda s: re.sub(r" (Elementary|Primary|Montessori|Community School|School)$", "", s)
lines = []
names = sorted(cat)
for i, a in enumerate(names):
    for b in names[i + 1:]:
        L = cat[a].boundary.intersection(cat[b].buffer(10))
        if L.length > 50:
            lines.append((short(a) + " / " + short(b), L))
area = unary_union([L for _, L in lines]).buffer(200)
roads = defaultdict(list)
for f in json.load(open(ROOT / "data/raw/basemap/metro/roads.json"))["features"]:
    nm = f["properties"].get("ROAD_NAME_FULL")
    if not nm or f["properties"].get("ROAD_CLASS") in ("highway", "freeway", "ramp", "lane", "driveway", "trail"):
        continue
    g = transform(F, shape(f["geometry"]))
    if g.intersects(area) and unary_union(list(cat.values())).buffer(30).intersects(g):
        roads[nm].append(g)
rows = []
for nm, gs in roads.items():
    g = unary_union(gs)
    along, crosses, which = 0.0, 0, set()
    for pair, L in lines:
        near = g.intersection(L.buffer(60)).length
        if near > 20:
            along += near; which.add(pair)
        x = g.intersection(L)
        if not x.is_empty:
            crosses += len(getattr(x, "geoms", [x])); which.add(pair)
    if which:
        rows.append({"street": nm, "score": round(along + 150 * crosses), "metres_near_line": round(along), "crossings": crosses,
                     "boundaries": "; ".join(sorted(which))})
rows.sort(key=lambda r: -r["score"])
with open(ROOT / "data/raw/45/locator_streets.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(len(rows), "streets")
for i, r in enumerate(rows, 1):
    print(f"{i:>3}. {r['street']:<24} {r['metres_near_line']:>5} m near, {r['crossings']} crossing(s)  {r['boundaries']}")
