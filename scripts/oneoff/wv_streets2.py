"""West Vancouver, round 2: which streets to look up next, given what the locator has already told us.
Uses the corrected map (wv_catchments_located.geojson) and the answered addresses (wv_points.json).
Score per street = 400 x (addresses that still disagree within 250 m) + metres of street along a line that has no
answered address within 250 m (untested) + 150 x crossings of untested lines. Streets already looked up are skipped."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import proj, ROOT
import csv, glob, json, re
from collections import defaultdict
from pathlib import Path
from shapely.geometry import shape, Point
from shapely.ops import transform, unary_union
F = proj(4326, 26910)
fs = json.load(open(ROOT / "data/raw/45/wv_catchments_located.geojson"))["features"]
cat = {f["properties"]["key"]: transform(F, shape(f["geometry"]).buffer(0)) for f in fs}
pts = [(Point(*F(lon, lat)), k) for lon, lat, k in json.load(open(ROOT / "data/raw/45/wv_points.json"))]
miss = [p for p, k in pts if not cat[k].buffer(3).contains(p)]
done = set()
for page in glob.glob(str(ROOT / "data/raw/45/locator/*_ranges.html")):
    m = re.search(r"address ranges associated with <strong>([^<]+)</strong>", open(page, errors="replace").read())
    done.add(m.group(1).lower())
keys = [k for k in cat if k not in ("BOWEN ISLAND COMMUNITY", "LIONS BAY")]
lines = []
for i, a in enumerate(keys):
    for b in keys[i + 1:]:
        L = cat[a].boundary.intersection(cat[b].buffer(10))
        if L.length > 50:
            lines.append((f"{a.title()} / {b.title()}", L))
tested = unary_union([p.buffer(250) for p, _ in pts])
untested = [(n, L.difference(tested)) for n, L in lines]
roads = defaultdict(list)
for f in json.load(open(ROOT / "data/raw/basemap/metro/roads.json"))["features"]:
    nm = f["properties"].get("ROAD_NAME_FULL")
    if nm and not re.search(r"Access|private|turning|lane$", nm) and f["properties"].get("ROAD_CLASS") not in ("highway", "freeway", "ramp"):
        roads[nm].append(transform(F, shape(f["geometry"])))
district = unary_union(list(cat.values())).buffer(30)
rows = []
for nm, gs in roads.items():
    if nm.lower() in done:
        continue
    g = unary_union(gs)
    if not g.intersects(district):
        continue
    near_miss = sum(1 for p in miss if g.distance(p) < 250)
    along, cross, which = 0.0, 0, set()
    for n, U in untested:
        if U.is_empty:
            continue
        a = g.intersection(U.buffer(60)).length
        x = g.intersection(U)
        c = 0 if x.is_empty else len(getattr(x, "geoms", [x]))
        if a > 20 or c:
            along += a; cross += c; which.add(n)
    for n, L in lines:
        if near_miss and g.distance(L) < 250:
            which.add(n)
    score = 400 * near_miss + along + 150 * cross
    if score > 60:
        rows.append({"street": nm, "score": round(score), "near_disagreements": near_miss, "untested_m": round(along),
                     "crossings": cross, "lines": "; ".join(sorted(which))})
rows.sort(key=lambda r: -r["score"])
with open(ROOT / "data/raw/45/locator_streets_round2.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(f"{len(miss)} addresses still disagree; {len(done)} streets done; {len(rows)} candidate streets")
for i, r in enumerate(rows[:45], 1):
    why = (f"{r['near_disagreements']} disagreeing address(es) nearby" if r["near_disagreements"] else "") + \
          ((", " if r["near_disagreements"] else "") + f"{r['untested_m']} m along untested line" if r["untested_m"] else "")
    print(f"{i:>3}. {r['street']:<22} {why:<52} {r['lines']}")
