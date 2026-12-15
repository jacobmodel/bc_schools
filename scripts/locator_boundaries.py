"""Which streets does the map say are catchment boundaries, and which of those has the School Locator confirmed?

Reads the block map (data/raw/<sd>/blocks_elementary.geojson from locator_blocks.py) and the answered positions
(locator_points.json). Re-cuts the land into the same blocks, labels each block from the map, and walks every pair of
neighbouring blocks with different schools: their shared edge is a stretch of boundary, and it runs along a street
(or a lane). A stretch is
  confirmed   when answers sit on both sides of it (both blocks answered, for their two schools),
  half        when only one side is answered,
  unconfirmed when neither side is.
Streets are ranked by the boundary length along them that is not yet confirmed: looking up such a street either shows
the split (even side one school, odd side another) and confirms the line, or shows one school on both sides and moves it.
A cross street is also listed for each stretch that runs along a lane or no street, since the line must cross it there.

Usage: python3 scripts/locator_boundaries.py 40  ->  data/raw/<sd>/LOOKUP_BOUNDARY_STREETS.csv, boundary_stretches.geojson"""
import csv, glob, json, re, sys
from collections import defaultdict
from pathlib import Path
from shapely import STRtree
from shapely.geometry import shape, mapping, Point
from shapely.ops import transform, unary_union, polygonize
from pyproj import Transformer
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import province

SD = int(sys.argv[1])
REGION = sys.argv[2] if len(sys.argv) > 2 else "metro"
D = ROOT / f"data/raw/{SD}"
F = Transformer.from_crs(4326, 3005, always_xy=True).transform
B = Transformer.from_crs(3005, 4326, always_xy=True).transform
STREETS = {"local", "collector", "arterial", "yield", "restricted", "unclassified", "strata", "highway"}
LANES = {"alleyway", "lane"}

ll = province.district_geom(SD).intersection(province.land_mask())
rivers = [shape(f["geometry"]) for f in json.load(open(ROOT / f"data/raw/basemap/{REGION}/rivers.json"))["features"]]
ll = ll.difference(unary_union([r for r in rivers if r.intersects(ll)]).buffer(0))
land = transform(F, ll).buffer(0)
roads = []
for f in json.load(open(ROOT / f"data/raw/basemap/{REGION}/roads.json"))["features"]:
    c = f["properties"].get("ROAD_CLASS")
    if c in STREETS | LANES | {"freeway", "ramp"}:
        g = shape(f["geometry"])
        if g.intersects(ll):
            roads.append((transform(F, g), c, f["properties"].get("ROAD_NAME_FULL") or ""))
units = [p for p in polygonize(unary_union([g for g, _, _ in roads] + [land.boundary]))
         if land.contains(p.representative_point()) and p.area > 50]
tree = STRtree(units)
rtree = STRtree([g for g, _, _ in roads])

# block labels from the map, answers per block
mp = [(f["properties"]["School"], transform(F, shape(f["geometry"]))) for f in json.load(open(D / "blocks_elementary.geojson"))["features"] if f["properties"].get("School")]
label = {}
for i, u in enumerate(units):
    ov = [(u.intersection(g).area, s) for s, g in mp if g.intersects(u)]   # the school covering most of the block
    label[i] = max(ov)[1] if ov and max(ov)[0] > 0.5 * u.area else None
answered = defaultdict(set)
for lon, lat, sch in json.load(open(D / "locator_points.json")):
    p = Point(*F(lon, lat))
    hit = next((int(i) for i in tree.query(p) if units[int(i)].contains(p)), int(tree.nearest(p)))
    answered[hit].add(sch)

def key(nm):   # 'E Eighth Ave' (road atlas) = 'EIGHTH AVE E' (locator)
    k = re.sub(r"\s+", " ", nm.lower()).strip()
    m = re.match(r"^(e|w|n|s) (.+)$", k)
    return f"{m.group(2)} {m.group(1)}" if m else k
done = set()
for page in glob.glob(str(D / "locator/*.html")):
    m = re.search(r"address ranges associated with <strong>([^<]+)</strong>", open(page, errors="replace").read())
    if m:
        done.add(key(m.group(1)))

stretches, per_street = [], defaultdict(lambda: defaultdict(float))
seen = set()
for i, u in enumerate(units):
    for j in tree.query(u.buffer(1)):
        j = int(j)
        if j <= i or label.get(i) is None or label.get(j) is None or label[i] == label[j]:
            continue
        edge = u.boundary.intersection(units[j].boundary)
        if edge.length < 5:
            continue
        a, b = label[i], label[j]
        state = ("confirmed" if a in answered[i] and b in answered[j]
                 else "half" if a in answered[i] or b in answered[j] else "unconfirmed")
        mid = edge.interpolate(0.5, normalized=True)
        near = [roads[int(k)] for k in rtree.query(mid.buffer(4))]
        named = [(nm, c) for g, c, nm in near if nm and c in STREETS and g.distance(mid) < 4]
        if named:
            street, along = named[0][0], "along"
        else:   # a lane or no road: the line crosses the nearest named street at an end of this stretch
            ends = [Point(edge.coords[0]), Point(edge.coords[-1])] if edge.geom_type == "LineString" else [mid]
            cand = [(g.distance(e), nm) for e in ends for g, c, nm in (roads[int(k)] for k in rtree.query(e.buffer(40))) if nm and c in STREETS]
            street, along = (min(cand)[1], "crosses") if cand else ("(no street)", "crosses")
        pair = " / ".join(sorted([a, b]))
        stretches.append({"type": "Feature", "properties": {"street": street, "how": along, "schools": pair, "state": state,
                                                            "m": round(edge.length)}, "geometry": mapping(transform(B, edge))})
        per_street[(street, along)][state] += edge.length
        per_street[(street, along)]["pairs:" + pair] += edge.length

rows = []
for (street, how), d in per_street.items():
    todo = d["unconfirmed"] + 0.5 * d["half"]
    pairs = sorted(((v, k[6:]) for k, v in d.items() if k.startswith("pairs:")), reverse=True)
    rows.append((todo, street, how, round(d["confirmed"]), round(d["half"]), round(d["unconfirmed"]),
                 "; ".join(p for _, p in pairs[:2]), key(street) in done))
rows.sort(reverse=True)
json.dump({"type": "FeatureCollection", "features": stretches}, open(D / "boundary_stretches.geojson", "w"))
tot = {s: sum(f["properties"]["m"] for f in stretches if f["properties"]["state"] == s) for s in ("confirmed", "half", "unconfirmed")}
print(f"SD{SD}: {sum(tot.values()) / 1000:.1f} km of boundary: confirmed {tot['confirmed'] / 1000:.1f}, one side answered "
      f"{tot['half'] / 1000:.1f}, unconfirmed {tot['unconfirmed'] / 1000:.1f}")
with open(D / "LOOKUP_BOUNDARY_STREETS.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["order", "street", "boundary_runs", "confirmed_m", "one_side_m", "unconfirmed_m", "between", "already_looked_up"])
    n = 0
    for todo, street, how, c, h, u, pairs, was in rows:
        if todo < 40:
            continue
        n += 1
        w.writerow([n, street, how, c, h, u, pairs, "yes" if was else ""])
        print(f"  {n:2d}. {street:24s} {how:8s} confirmed {c:5d} m  one side {h:5d} m  unconfirmed {u:5d} m  {pairs}"
              + ("   (looked up already)" if was else ""))
