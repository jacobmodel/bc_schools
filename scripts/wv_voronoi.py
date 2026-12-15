"""West Vancouver: rebuild the catchments from points, so the School Locator's answers win cleanly.

Points: every answered address range is geocoded at several house numbers (parcel points, so each sits on its lot),
labelled with the range's Kindergarten school. Everywhere else, a 25 m grid takes its school from the traced
catchments (wv_catchments.geojson: the 2018 map refit to roads), except within 70 m of an answered address, where
the answers alone decide. Each spot goes to its nearest point (Voronoi), cells are merged by school, smoothed,
and clipped to West Vancouver's land; slivers and stray islands join the catchment around them.
Writes data/raw/45/wv_catchments_located.geojson (replacing the strip-based version from wv_rebuild.py) and its points,
data/raw/45/wv_points.json (locator_points.json is now locator_map.py's)."""
import csv, json, re, sqlite3, time, urllib.parse, urllib.request
from pathlib import Path
import numpy as np
from shapely.geometry import shape, Point, MultiPoint, mapping, box
from shapely.ops import transform, unary_union, voronoi_diagram
from shapely.strtree import STRtree
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
import os
HOLD = os.environ.get("HOLDOUT", "")   # leave one street's answers out (locator_cv.py LOSO_DIR=...); OUT=path then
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
# BC's land outline is simplified and clips the first row of waterfront lots; cut the municipal area with the detailed
# Freshwater Atlas shoreline instead, keeping pieces that are mostly land or hold answered addresses
from shapely.ops import polygonize
coast = unary_union([transform(F, shape(f["geometry"])) for f in json.load(open(ROOT / "data/raw/basemap/metro/coast.json"))["features"]])
_answered = []
for r in [r for r in csv.DictReader(open(ROOT / "data/raw/45/locator_answers.csv")) if r["street"] != HOLD]:
    for n in (r["from"], r["to"]):
        x_, y_, sc_ = geocode(f"{int(n)} {r['street'].title()}, West Vancouver, BC")
        if x_ is not None and sc_ >= 90:
            _answered.append(Point(*F(x_, y_)))
_ans = MultiPoint(_answered)
pieces = list(polygonize(unary_union([muni.boundary, coast.intersection(muni.buffer(50))])))
keep = [q for q in pieces if muni.buffer(1).contains(q.representative_point()) and
        (q.intersection(land).area > 0.5 * q.area or q.intersects(_ans))]
shore_land = unary_union(keep).buffer(0) if keep else muni.intersection(land)
area = shore_land.union(muni.intersection(land)).union(unary_union(list(base.values()))).intersection(muni.buffer(1)).buffer(0)
print(f"land: {area.area / 1e4:.0f} ha (BC outline alone {muni.intersection(land).area / 1e4:.0f} ha)")
keys = sorted(base)
tree = STRtree([base[k] for k in keys])

# 1. answered addresses
labels, lab_meta = [], []  # lab_meta: (street, odd/even) for each label
for r in [r for r in csv.DictReader(open(ROOT / "data/raw/45/locator_answers.csv")) if r["street"] != HOLD]:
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
            labels.append((Point(*F(x, y)), k)); lab_meta.append((street, n % 2))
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

# 2b. boundaries that run along a street follow the street. Both the 2018 trace and the Voronoi between house points on
# opposite sides wobble back and forth across a street that is the real line (Trans-Canada at Westcot, Keith Rd at
# Keith Pl). For each road, stations every 20 m look at each side 25 m out: the school of the answered addresses there
# (majority within 40 m), else the traced map. Where one stretch (>=160 m) has two different schools on its two sides
# at >=60% of stations, labels go 12 m either side of the centreline, nearer than any house, so the line runs down it.
from collections import Counter
from shapely import STRtree as _T
lines = unary_union([base[a].boundary.intersection(base[b].buffer(10)) for i, a in enumerate(keys) for b in keys[i + 1:]])
ans_tree, ans_k = _T([p for p, _ in labels]), [k for _, k in labels]
by_road = {}
for f in json.load(open(ROOT / "data/raw/basemap/metro/roads.json"))["features"]:
    cls = f["properties"].get("ROAD_CLASS")
    if cls in ("freeway", "highway", "arterial", "collector", "local"):
        g = transform(F, shape(f["geometry"]))
        if g.intersects(area):
            by_road.setdefault((f["properties"].get("ROAD_NAME_FULL") or "?", "local" if cls == "local" else "hwy" if cls in ("freeway", "highway") else "main"), []).append(g)
# 2a. a street whose two sides go to different schools (odd numbers to one, even to the other) is the line itself.
# The geocoder often puts both sides' houses on the centreline, so their points interleave and the Voronoi wobbles
# across the street. Here the odd/even answers name the two schools, the average offset of odd vs even points (or
# the traced map) says which side is which, and the houses are moved 18 m to their own side.
street_runs = []
for (name, local), gs in by_road.items():
    idx = [i for i, (st_, _) in enumerate(lab_meta) if st_ == name]
    if not idx:
        continue
    for g in gs:
        for t in np.arange(0, g.length, 20):
            p = g.interpolate(t)
            near = [i for i in idx if labels[i][0].distance(p) < 60]
            odd = Counter(labels[i][1] for i in near if lab_meta[i][1]); even = Counter(labels[i][1] for i in near if not lab_meta[i][1])
            if not odd or not even:
                continue
            ko, ke = odd.most_common(1)[0][0], even.most_common(1)[0][0]
            if ko == ke:
                continue
            a_, b_ = g.interpolate(max(0, t - 5)), g.interpolate(min(g.length, t + 5))
            dx, dy = b_.x - a_.x, b_.y - a_.y; d = (dx * dx + dy * dy) ** 0.5 or 1
            nx, ny = -dy / d, dx / d
            wide = [i for i in idx if labels[i][0].distance(p) < 120]
            off = lambda i: (labels[i][0].x - p.x) * nx + (labels[i][0].y - p.y) * ny
            o = [off(i) for i in wide if lab_meta[i][1]]; e = [off(i) for i in wide if not lab_meta[i][1]]
            gap = (sum(o) / len(o) - sum(e) / len(e)) if o and e else 0
            if abs(gap) < 2:  # points give no side; ask the traced map
                bl = tree.query(Point(p.x + 35 * nx, p.y + 35 * ny), predicate="intersects")
                gap = 1 if len(bl) and keys[bl[0]] == ko else -1 if len(bl) and keys[bl[0]] == ke else 0
            if not gap:
                continue
            kl, kr = (ko, ke) if gap > 0 else (ke, ko)
            street_runs.append((name, p, nx, ny, kl, kr))
moved = 0
for name, p, nx, ny, kl, kr in street_runs:
    road_labels_a = [(Point(p.x + 12 * nx, p.y + 12 * ny), kl), (Point(p.x - 12 * nx, p.y - 12 * ny), kr)]
    labels.extend(road_labels_a); lab_meta.extend([("", -1)] * 2)
    for i, (q, k) in enumerate(labels):
        if lab_meta[i][0] == name and q.distance(p) < 15 and k in (kl, kr):
            sgn = 1 if k == kl else -1
            labels[i] = (Point(p.x + 18 * sgn * nx, p.y + 18 * sgn * ny), k); moved += 1
for name in sorted({r[0] for r in street_runs}):
    print(f"  {name}: odd and even sides differ along about {sum(1 for r in street_runs if r[0] == name) * 20} m; line put on the street")
print(f"  {moved} centreline address points moved to their side")
ans_tree, ans_k = _T([p for p, _ in labels]), [k for _, k in labels]

def school_at(q):
    i = ans_tree.query(q.buffer(40))
    if len(i):
        return Counter(ans_k[j] for j in i).most_common(1)[0][0]
    i = tree.query(q, predicate="intersects")
    return keys[i[0]] if len(i) else None
road_labels, road_zone = [], []
for (name, cls), gs in by_road.items():
    reach = 40 if cls == "local" else 70
    probe, put = (45, 25) if cls == "hwy" else (25, 12)  # divided highways: look past the far carriageway
    st = []
    for g in gs:
        for t in np.arange(0, g.length, 20):
            p = g.interpolate(t)
            if lines.distance(p) > reach and not len(ans_tree.query(p.buffer(50))):
                continue
            a_, b_ = g.interpolate(max(0, t - 5)), g.interpolate(min(g.length, t + 5))
            dx, dy = b_.x - a_.x, b_.y - a_.y; d = (dx * dx + dy * dy) ** 0.5 or 1
            nx, ny = -dy / d, dx / d
            l, r = school_at(Point(p.x + probe * nx, p.y + probe * ny)), school_at(Point(p.x - probe * nx, p.y - probe * ny))
            if l == r and cls != "local":  # the traced line wanders up to ~100 m off a main road: look further out
                l2, r2 = school_at(Point(p.x + 100 * nx, p.y + 100 * ny)), school_at(Point(p.x - 100 * nx, p.y - 100 * ny))
                l, r = (l2, r) if l2 != r else (l, r2)
            st.append((p, l, r, Point(p.x + put * nx, p.y + put * ny), Point(p.x - put * nx, p.y - put * ny)))
    if not st:
        continue
    blobs = unary_union([x[0].buffer(30) for x in st])
    for blob in getattr(blobs, "geoms", [blobs]):
        run = [x for x in st if blob.contains(x[0])]
        if len(run) < 8:
            continue
        pair = Counter(frozenset((l, r)) for _, l, r, _, _ in run if l and r and l != r).most_common(1)
        if not pair or pair[0][1] < 0.6 * len(run):
            continue
        a_k, b_k = tuple(pair[0][0])
        for p, l, r, L, R in run:
            side = (a_k, b_k) if (l == a_k or r == b_k) else (b_k, a_k)
            road_labels += [(L, side[0]), (R, side[1])]
        road_zone.append(blob.buffer(5))
        print(f"  {name}: line follows the road for about {len(run) * 20} m ({a_k.title()} / {b_k.title()})")
if road_zone:
    rz = unary_union(road_zone)
    grid = [(p, k) for p, k in grid if not rz.contains(p)]

# 3. nearest point decides; merge by school
pts = labels + road_labels + grid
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

_real = [(p, k) for (p, k), m in zip(labels, lab_meta) if m[1] >= 0]
ok = sum(1 for p, k in _real if out[k].buffer(3).contains(p))
print(f"answered points inside their school's catchment: {ok}/{len(_real)} ({ok / len(_real) * 100:.1f}%)")
feats = [{"type": "Feature", "properties": {**props[k], "source": "Traced from the West Vancouver Schools boundary map (~2018), refit to roads, "
          "then redrawn around the district School Locator's answers"}, "geometry": mapping(transform(B, g))} for k, g in sorted(out.items())]
feats += [{"type": "Feature", "properties": props[k], "geometry": mapping(transform(B, g))} for k, g in single.items()]
json.dump({"type": "FeatureCollection", "features": feats}, open(os.environ.get("OUT", ROOT / "data/raw/45/wv_catchments_located.geojson"), "w"))
if not HOLD:
    json.dump([[*B(p.x, p.y), k] for p, k in _real], open(ROOT / "data/raw/45/wv_points.json", "w"))
print("islands:", {k.title(): len(getattr(g, "geoms", [g])) for k, g in out.items() if len(getattr(g, "geoms", [g])) > 1})
