"""West Vancouver: rebuild the catchments from points, so the School Locator's answers win cleanly.

Points: every answered address range is geocoded at several house numbers (parcel points, so each sits on its lot),
labelled with the range's Kindergarten school. Everywhere else, a 25 m grid takes its school from the traced
catchments (wv_catchments.geojson: the 2018 map refit to roads), except within 70 m of an answered address, where
the answers alone decide. Each spot goes to its nearest point (Voronoi), cells are merged by school, smoothed,
and clipped to West Vancouver's land; slivers and stray islands join the catchment around them.
Writes data/raw/45/wv_catchments_located.geojson (replacing the strip-based version from wv_rebuild.py)."""
import csv, json, re, sqlite3, time, urllib.parse, urllib.request
from pathlib import Path
import numpy as np
from shapely.geometry import shape, Point, MultiPoint, mapping, box
from shapely.ops import transform, unary_union, voronoi_diagram
from shapely.strtree import STRtree
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
F = Transformer.from_crs(4326, 26910, always_xy=True).transform
B = Transformer.from_crs(26910, 4326, always_xy=True).transform
db = sqlite3.connect(ROOT / "data/build/wv_geocode.sqlite")
db.execute("create table if not exists g (q text primary key, x real, y real, score int)")


def geocode(q):
    r = db.execute("select x, y, score from g where q=?", (q,)).fetchone()
    if r is None:
        u = "https://geocoder.api.gov.bc.ca/addresses.json?" + urllib.parse.urlencode(
            {"addressString": q, "maxResults": 1, "outputSRS": 4326, "locationDescriptor": "parcelPoint", "interpolation": "adaptive"})
        d = json.load(urllib.request.urlopen(u, timeout=30)); time.sleep(0.4)
        f = (d.get("features") or [None])[0]
        r = (*f["geometry"]["coordinates"], f["properties"].get("score", 0)) if f else (None, None, 0)
        db.execute("insert or replace into g values (?,?,?,?)", (q, *r)); db.commit()
    return r


SHORT = {"Cypress Park Primary": "CYPRESS PARK", "Caulfeild Elementary": "CAULFEILD", "West Bay Elementary": "WEST BAY",
         "Hollyburn Elementary": "HOLLYBURN", "Westcot Elementary": "WESTCOT", "Ridgeview Elementary": "RIDGEVIEW",
         "Irwin Park Elementary": "IRWIN PARK", "Chartwell Elementary": "CHARTWELL", "Eagle Harbour Montessori": "EAGLE HARBOUR",
         "Gleneagles Ch`axay Elementary": "GLENEAGLES", "Gleneagles Elementary": "GLENEAGLES"}
src = json.load(open(ROOT / "data/raw/45/wv_catchments.geojson"))
props = {f["properties"]["key"]: f["properties"] for f in src["features"]}
base = {f["properties"]["key"]: transform(F, shape(f["geometry"]).buffer(0)) for f in src["features"]}
single = {k: base.pop(k) for k in ("BOWEN ISLAND COMMUNITY", "LIONS BAY")}  # one-school municipalities: untouched

# West Vancouver's land, and the traced map stretched to cover all of it (nearest traced catchment)
muni = unary_union([transform(F, shape(f["geometry"])) for f in json.load(open(ROOT / "data/raw/basemap/metro/municipalities.json"))["features"]
                    if f["properties"].get("ADMIN_AREA_ABBREVIATION") == "West Vancouver"]).buffer(0)
land = transform(F, shape(json.load(open(ROOT / "data/build/bc_land.json"))["geometry"])).buffer(0)
area = muni.intersection(land).union(unary_union(list(base.values()))).buffer(0)
keys = sorted(base)
tree = STRtree([base[k] for k in keys])

# 1. answered addresses
labels = []
for r in csv.DictReader(open(ROOT / "data/raw/45/locator_answers.csv")):
    if not r["elementary"]:
        continue
    k = SHORT.get(re.sub(r"^[K\d]+\s*-\s*\d+\s+", "", r["elementary"].split(";")[0]).strip())
    if not k:
        continue
    a, b = int(r["from"]), int(r["to"])
    street = r["street"].title()
    nums = sorted({a, b} | set(range(a, b + 1, 2)[:: max(1, len(range(a, b + 1, 2)) // 8)]))  # up to ~10 per range
    for n in nums:
        x, y, sc = geocode(f"{n} {street}, West Vancouver, BC")
        if x is not None and sc >= 90:
            labels.append((Point(*F(x, y)), k))
print(f"{len(labels)} answered address points")
lab_pts = MultiPoint([p for p, _ in labels])
near_answer = lab_pts.buffer(70)

# 2. background grid from the traced map
x0, y0, x1, y1 = area.bounds
grid = []
for x in np.arange(x0, x1, 25):
    for y in np.arange(y0, y1, 25):
        p = Point(x, y)
        if not area.contains(p) or near_answer.contains(p):
            continue
        i = tree.query(p, predicate="intersects")
        if len(i):
            grid.append((p, keys[i[0]]))
        else:
            j = tree.nearest(p); grid.append((p, keys[j]))
print(f"{len(grid)} background grid points")

# 3. nearest point decides; merge by school
pts = labels + grid
cells = voronoi_diagram(MultiPoint([p for p, _ in pts]), envelope=area.envelope.buffer(200))
ptree = STRtree([p for p, _ in pts])
by = {}
for c in cells.geoms:
    i = ptree.query(c, predicate="contains")
    if not len(i):
        continue
    by.setdefault(pts[i[0]][1], []).append(c)
out = {k: unary_union(v).intersection(area).buffer(0) for k, v in by.items()}

# 4. tidy: smooth the grid's staircase, then give stray islands to the catchment around them
out = {k: g.buffer(20, join_style=1).buffer(-40, join_style=1).buffer(20, join_style=1).simplify(4).intersection(area) for k, g in out.items()}
school_pt = {}  # each catchment keeps the part that holds most of its answered addresses (else its largest part)
for k, g in list(out.items()):
    parts = list(getattr(g, "geoms", [g]))
    own = [p for p, kk in labels if kk == k]
    main = max(parts, key=lambda q: (sum(1 for p in own if q.buffer(5).contains(p)), q.area))
    keep = [q for q in parts if q is main or q.area > 20000 or sum(1 for p in own if q.buffer(5).contains(p)) >= 3]  # one stray geocode makes no island
    out[k] = unary_union(keep)
covered = unary_union(list(out.values()))
for piece in getattr(area.difference(covered.buffer(0.5)), "geoms", [area.difference(covered.buffer(0.5))]):
    if piece.area < 1:
        continue
    nb = max(out, key=lambda k: out[k].buffer(3).intersection(piece.buffer(3)).area)
    out[nb] = out[nb].union(piece.buffer(0.6)).buffer(0)
# overlaps from the fill: first come keeps it
seen = None
for k in sorted(out, key=lambda k: -out[k].area):
    if seen is not None:
        out[k] = out[k].difference(seen).buffer(0)
    seen = out[k] if seen is None else seen.union(out[k])

# close the hairline slits left where neighbours were trimmed against each other
from shapely.geometry import Polygon
U = unary_union(list(out.values()))
for poly in getattr(U, "geoms", [U]):
    for ring in poly.interiors:
        h = Polygon(ring)
        if h.area < 2000:
            nb = max(out, key=lambda k: out[k].buffer(1).intersection(h.buffer(1)).area)
            out[nb] = out[nb].union(h.buffer(0.3)).buffer(0)
seen = None
for k in sorted(out, key=lambda k: -out[k].area):
    if seen is not None:
        out[k] = out[k].difference(seen).buffer(0)
    seen = out[k] if seen is None else seen.union(out[k])

ok = sum(1 for p, k in labels if out[k].buffer(3).contains(p))
print(f"answered points inside their school's catchment: {ok}/{len(labels)} ({ok / len(labels) * 100:.0f}%)")
feats = [{"type": "Feature", "properties": {**props[k], "source": "Traced from the West Vancouver Schools boundary map (~2018), refit to roads, "
          "then redrawn around the district School Locator's answers"}, "geometry": mapping(transform(B, g))} for k, g in sorted(out.items())]
feats += [{"type": "Feature", "properties": props[k], "geometry": mapping(transform(B, g))} for k, g in single.items()]
json.dump({"type": "FeatureCollection", "features": feats}, open(ROOT / "data/raw/45/wv_catchments_located.geojson", "w"))
json.dump([[*B(p.x, p.y), k] for p, k in labels], open(ROOT / "data/raw/45/locator_points.json", "w"))
print("islands:", {k.title(): len(getattr(g, "geoms", [g])) for k, g in out.items() if len(getattr(g, "geoms", [g])) > 1})
