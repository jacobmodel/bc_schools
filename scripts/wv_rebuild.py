"""West Vancouver: correct the traced catchments with the School Locator's answers (data/raw/45/locator_answers.csv).

Each answered range is placed on the map at its two end addresses (BC Address Geocoder, parcel points, so they sit on
the right side of the street) and labelled with its Kindergarten school. Only where an
answer disagrees with the map: the area nearer that address than any other answered address (within 120 m, near our
lines) moves to the school the locator names. Where the locator agrees, the traced line stands.
Writes data/raw/45/wv_catchments_located.geojson (same keys as wv_catchments.geojson) and a short report."""
import csv, json, re, sqlite3, time, urllib.parse, urllib.request
from pathlib import Path
import numpy as np
from shapely.geometry import shape, Point, MultiPoint, mapping
from shapely.ops import transform, unary_union, voronoi_diagram
from pyproj import Transformer
ROOT = Path(__file__).resolve().parents[1]
F = Transformer.from_crs(4326, 26910, always_xy=True).transform
B = Transformer.from_crs(26910, 4326, always_xy=True).transform
db = sqlite3.connect(ROOT / "data/build/wv_geocode.sqlite"); db.execute("create table if not exists g (q text primary key, x real, y real, score int)")


def geocode(q):
    r = db.execute("select x, y, score from g where q=?", (q,)).fetchone()
    if r is None:
        u = "https://geocoder.api.gov.bc.ca/addresses.json?" + urllib.parse.urlencode(
            {"addressString": q, "maxResults": 1, "outputSRS": 4326, "locationDescriptor": "parcelPoint", "interpolation": "adaptive"})
        d = json.load(urllib.request.urlopen(u, timeout=30)); time.sleep(0.6)
        f = (d.get("features") or [None])[0]
        r = (*f["geometry"]["coordinates"], f["properties"].get("score", 0)) if f else (None, None, 0)
        db.execute("insert or replace into g values (?,?,?,?)", (q, *r)); db.commit()
    return r


SHORT = {"Cypress Park Primary": "CYPRESS PARK", "Caulfeild Elementary": "CAULFEILD", "West Bay Elementary": "WEST BAY",
         "Hollyburn Elementary": "HOLLYBURN", "Westcot Elementary": "WESTCOT", "Ridgeview Elementary": "RIDGEVIEW",
         "Irwin Park Elementary": "IRWIN PARK", "Chartwell Elementary": "CHARTWELL", "Eagle Harbour Montessori": "EAGLE HARBOUR",
         "Gleneagles Ch`axay Elementary": "GLENEAGLES", "Gleneagles Elementary": "GLENEAGLES"}
src = json.load(open(ROOT / "data/raw/45/wv_catchments.geojson"))
polys = {f["properties"]["key"]: transform(F, shape(f["geometry"]).buffer(0)) for f in src["features"]}
labels = []  # (point, key)
for r in csv.DictReader(open(ROOT / "data/raw/45/locator_answers.csv")):
    if not r["elementary"]:
        continue
    first = r["elementary"].split(";")[0]
    k_school = re.sub(r"^[K\d]+\s*-\s*\d+\s+", "", first).strip()  # the Kindergarten school names the area
    key = SHORT.get(k_school)
    if not key:
        print("no key for", k_school); continue
    street = r["street"].title().replace(" Rd", " Rd").replace(" Ave", " Ave")
    for n in {int(r["from"]), int(r["to"]), (int(r["from"]) + int(r["to"])) // 2 // 2 * 2 + (int(r["from"]) % 2)}:
        x, y, sc = geocode(f"{n} {street}, West Vancouver, BC")
        if x is not None and sc >= 80:
            labels.append((Point(*F(x, y)), key))
print(len(labels), "labelled addresses")
# disagreements with the traced map
wrong = [(p, k) for p, k in labels if not polys[k].buffer(5).contains(p)]
big = [(p, k) for p, k in wrong if polys[k].distance(p) > 30]  # small misses are the trace's own error: the street rule fixes those
print(len(wrong), "of", len(labels), "fall outside the traced catchment of their school")
keys = sorted(polys)
lines = unary_union([polys[a].boundary.intersection(polys[b].buffer(10)) for i, a in enumerate(keys) for b in keys[i + 1:]])
corridor = lines.buffer(250)
pts = MultiPoint([p for p, _ in labels])
cells = voronoi_diagram(pts, envelope=corridor.envelope.buffer(500))
fix = {}
WRONG = set()  # patches around single addresses came out as blobs; misses are listed for the next lookups instead
print('big misses to look up next:', [(round(B(p.x, p.y)[0], 5), round(B(p.x, p.y)[1], 5), k) for p, k in big])
for c in cells.geoms:
    p, k = next(((p, k) for p, k in labels if c.contains(p)), (None, None))
    if p is None or id(p) not in WRONG:  # where the locator agrees with the map, the map stands
        continue
    zone = c.intersection(corridor).intersection(p.buffer(120))
    if not zone.is_empty:
        fix.setdefault(k, []).append(zone)
fixed_area = unary_union([g for v in fix.values() for g in v])
out = {}
district = unary_union(list(polys.values()))
for k, g in polys.items():
    g2 = g.difference(fixed_area)
    if k in fix:
        g2 = g2.union(unary_union(fix[k]).intersection(district))
    out[k] = g2.buffer(0)
# Along a street: where both sides of an answered stretch go to one school, the street there and its lots (50 m either
# side) belong to that school; where the school changes between two answered stretches, the change falls halfway
# between them. (Done first: the rules below, for streets that are themselves the line, then override.)
from shapely.geometry import LineString
from shapely.ops import substring, linemerge
_roads = {}
for f in json.load(open(ROOT / "data/raw/basemap/metro/roads.json"))["features"]:
    _roads.setdefault((f["properties"].get("ROAD_NAME_FULL") or "").lower(), []).append(transform(F, shape(f["geometry"])))
_ans = list(csv.DictReader(open(ROOT / "data/raw/45/locator_answers.csv")))
def _k(r):
    return SHORT.get(re.sub(r"^[K\d]+\s*-\s*\d+\s+", "", r["elementary"].split(";")[0]).strip())
import os
for street in ([] if os.environ.get("NO_ALONG") else sorted({r["street"] for r in _ans})):
    rs = [r for r in _ans if r["street"] == street and r["elementary"] and _k(r)]
    iv = []  # (lo, hi, school) where the two sides agree (or only one side is known there)
    for r in rs:
        a, b, k = int(r["from"]), int(r["to"]), _k(r)
        c = (a + b) / 2
        others = [x for x in rs if x["side"] != r["side"]]
        opp = [x for x in others if int(x["from"]) <= b + 10 and int(x["to"]) >= a - 10]  # the range(s) facing it
        if not opp:  # none overlaps: the nearest one, if close
            near = sorted(others, key=lambda x: abs((int(x["from"]) + int(x["to"])) / 2 - c))[:1]
            opp = [x for x in near if abs((int(x["from"]) + int(x["to"])) / 2 - c) < 150]
        if opp and all(_k(x) == k for x in opp):  # both sides agree here (one known side alone could be a boundary street)
            iv.append((a, b, k))
    if len(iv) < 2:
        continue
    iv.sort()
    merged = [list(iv[0])]
    for a, b, k in iv[1:]:
        if k == merged[-1][2]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            mid = (merged[-1][1] + a) / 2
            merged[-1][1] = max(merged[-1][1], mid); merged.append([min(a, mid), b, k])
    if len({m[2] for m in merged}) < 2:
        continue  # one school all along: nothing to place (the whole-street rule handles short ones)
    for i in range(len(merged) - 1):  # close the gaps: each stretch runs to the halfway point
        mid = (merged[i][1] + merged[i + 1][0]) / 2
        merged[i][1] = mid; merged[i + 1][0] = mid
    name = street.title()
    whole = unary_union(_roads.get(name.lower(), []))
    if whole.is_empty:
        continue
    whole = linemerge(whole) if whole.geom_type == "MultiLineString" else whole
    pieces = list(getattr(whole, "geoms", [whole]))  # a street can come in separate pieces (Keith Rd, east and west)
    def pt(n):
        x, y, sc = geocode(f"{int(n)} {name}, West Vancouver, BC")
        return None if x is None or sc < 80 else Point(*F(x, y))
    placed = []
    for lo, hi, k in merged:
        a, b = pt(lo), pt(hi)
        if a is None or b is None:
            continue
        if a.distance(b) < 20:
            continue
        # the street between the two end addresses: every piece of it (road data splits streets into many segments)
        # inside a corridor along the straight line from one end to the other, cut off at the two ends
        corridor = LineString([a.coords[0], b.coords[0]]).buffer(max(120, 0.3 * a.distance(b)), cap_style=2)
        seg = whole.intersection(corridor)
        if seg.is_empty or seg.length < 20:
            continue
        strip = seg.buffer(50, cap_style=2).intersection(corridor).intersection(district)
        for kk in out:
            if kk != k:
                out[kk] = out[kk].difference(strip).buffer(0)
        out[k] = out[k].union(strip).buffer(0)
        placed.append(f"{k.title()} {int(lo)}-{int(hi)}")
    if placed:
        print(f"  {name} along the street: " + ", ".join(placed))

# Streets that are the boundary: where one side of a street goes to school A and the other side to B over the same
# house numbers, the line runs down that street. Between the first and last such address, give each side of the
# centreline (60 m deep) to its school, trading only between A and B.
from shapely.geometry import LineString
from shapely.ops import substring
roads_by = {}
for f in json.load(open(ROOT / "data/raw/basemap/metro/roads.json"))["features"]:
    roads_by.setdefault((f["properties"].get("ROAD_NAME_FULL") or "").lower(), []).append(transform(F, shape(f["geometry"])))
ans = list(csv.DictReader(open(ROOT / "data/raw/45/locator_answers.csv")))
def kschool(r):
    return SHORT.get(re.sub(r"^[K\d]+\s*-\s*\d+\s+", "", r["elementary"].split(";")[0]).strip())
pairs = {}
def faces(r, other_side, school):
    """the opposite side shows `school` across from r: an opposite range overlapping r's numbers, or ranges of that
    school both just before and just after it (single-address ranges leave gaps between them)"""
    a, b = int(r["from"]), int(r["to"])
    opp = [x for x in ans if x["street"] == r["street"] and x["side"] == other_side and x["elementary"]]
    if any(kschool(x) == school and int(x["from"]) <= b and int(x["to"]) >= a for x in opp):
        return True
    before = [x for x in opp if int(x["to"]) < a and a - int(x["to"]) < 150]
    after = [x for x in opp if int(x["from"]) > b and int(x["from"]) - b < 150]
    return bool(before and after) and all(kschool(x) == school for x in before + after)
for e in [r for r in ans if r["side"] == "even" and r["elementary"]]:
    for o in [r for r in ans if r["side"] == "odd" and r["street"] == e["street"] and r["elementary"]]:
        a, b = kschool(e), kschool(o)
        if a and b and a != b and abs((int(e["from"]) + int(e["to"])) - (int(o["from"]) + int(o["to"]))) / 2 < 200 \
                and faces(e, "odd", b) and faces(o, "even", a):
            pairs.setdefault((e["street"], a, b), []).extend([int(e["from"]), int(e["to"]), int(o["from"]), int(o["to"])])
for (street, even_k, odd_k), nums in pairs.items():
    name = street.title()
    line = unary_union(roads_by.get(name.lower(), []))
    if line.is_empty:
        continue
    from shapely.ops import linemerge
    line = linemerge(line) if line.geom_type == "MultiLineString" else line
    if line.geom_type != "LineString":
        line = max(line.geoms, key=lambda g: g.length)
    ends = []
    for n in (min(nums), max(nums)):
        x, y, sc = geocode(f"{n} {name}, West Vancouver, BC")
        if x is not None:
            ends.append(line.project(Point(*F(x, y))))
    if len(ends) < 2:
        continue
    seg = substring(line, min(ends), max(ends))
    if seg.length < 30:
        continue
    left, right = seg.buffer(60, single_sided=True), seg.buffer(-60, single_sided=True)
    # which side the even numbers are on: the geocoded even address
    x, y, _ = geocode(f"{[n for n in nums if n % 2 == 0][0]} {name}, West Vancouver, BC")
    even_side, odd_side = (left, right) if left.distance(Point(*F(x, y))) < right.distance(Point(*F(x, y))) else (right, left)
    pair_area = out[even_k].union(out[odd_k])
    out[even_k] = out[even_k].difference(odd_side).union(even_side.intersection(pair_area)).buffer(0)
    out[odd_k] = out[odd_k].difference(even_side).union(odd_side.intersection(pair_area)).buffer(0)
    print(f"  {name} {min(nums)}-{max(nums)}: line runs down the street ({even_k.title()} on the even side, {odd_k.title()} on the odd), {seg.length:.0f} m")
# Streets answered in full that all go to one school (a cul-de-sac or short street): the street and its lots (50 m
# either side) belong to that school.
import glob
for page in glob.glob(str(ROOT / "data/raw/45/locator/*_ranges.html")):
    t = open(page, errors="replace").read()
    street = re.search(r"address ranges associated with <strong>([^<]+)</strong>", t).group(1)
    listed = {(side, int(a), int(b)) for side in ("even", "odd") for blk in [re.search(r'<ul class="%s">(.*?)</ul>' % side, t, re.S)]
              for a, b in re.findall(r"StreetRange=(\d+)%20%2D%20(\d+)", blk.group(1) if blk else "")}
    got = {(r["side"], int(r["from"]), int(r["to"])): kschool(r) for r in ans if r["street"] == street and r["elementary"]}
    if not listed or not listed <= set(got) or len(set(got[k] for k in listed)) != 1:
        continue
    k = got[next(iter(listed))]
    g = unary_union(roads_by.get(street.title().lower(), []))
    if g.is_empty or g.length > 3000:  # answered in full, so length is no worry; just not the long arterials
        continue
    zone = g.buffer(50).intersection(district)
    for kk in out:
        if kk != k:
            out[kk] = out[kk].difference(zone).buffer(0)
    out[k] = out[k].union(zone).buffer(0)
    print(f"  {street.title()}: every address goes to {k.title()}, so the street and its lots do")
# Fill to the shore: the 2018 trace's coastline was rough and left waterfront lots in no catchment. Everything on
# West Vancouver's land (its municipal boundary, which follows the shore) that no catchment covers goes to the catchment it borders most.
muni = unary_union([transform(F, shape(f["geometry"])) for f in json.load(open(ROOT / "data/raw/basemap/metro/municipalities.json"))["features"]
                    if f["properties"].get("ADMIN_AREA_ABBREVIATION") == "West Vancouver"]).buffer(0)
land = transform(F, shape(json.load(open(ROOT / "data/build/bc_land.json"))["geometry"])).buffer(0)
gap = muni.intersection(land).difference(unary_union(list(out.values())).buffer(1))  # (municipal boundary alone scored worse)
filled = 0
for piece in getattr(gap, "geoms", [gap]):
    if piece.area < 50:
        continue
    best = max(out, key=lambda k: out[k].buffer(5).intersection(piece.buffer(5)).area)
    if out[best].distance(piece) < 10:
        out[best] = out[best].union(piece.buffer(1)).buffer(0); filled += piece.area
print(f"  filled {filled / 1e4:.1f} ha of shoreline and edge gaps")
moved = sum(polys[k].symmetric_difference(out[k]).area for k in polys) / 2
print(f"area reassigned: {moved / 1e4:.1f} ha")
feats = []
for f in src["features"]:
    k = f["properties"]["key"]
    feats.append({"type": "Feature", "properties": {**f["properties"], "source": f["properties"].get("source", "") + "; corrected with the district School Locator"},
                  "geometry": mapping(transform(B, out[k]))})
json.dump({"type": "FeatureCollection", "features": feats}, open(ROOT / "data/raw/45/wv_catchments_located.geojson", "w"))
json.dump([[*B(p.x, p.y), k] for p, k in labels], open(ROOT / "data/raw/45/locator_points.json", "w"))
