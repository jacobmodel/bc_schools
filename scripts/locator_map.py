"""Provisional catchments from School Locator answers alone (for a district with no map to correct, e.g. New Westminster).

Each answered range (data/raw/<sd>/locator_answers.csv) is placed at its two end addresses with the BC Address Geocoder
and labelled with its elementary school; each school's own site is a point for that school too. The district's land is
split between the points (Voronoi), and cells are merged by school. Lines run halfway between two answered addresses
for different schools, so they are only as good as the answers near them: locator_streets.py MAP=<this output> then
ranks the streets that would test the lines still far from any answer.

Usage: python3 scripts/locator_map.py 40   ->  data/raw/40/locator_points.json, data/raw/40/located_elementary.geojson"""
import csv, json, re, sys, unicodedata
from pathlib import Path
from shapely.geometry import shape, mapping, Point, MultiPoint
from shapely.ops import transform, unary_union, voronoi_diagram
from pyproj import Transformer
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import province
from geocode import geocode

SD = int(sys.argv[1])
D = ROOT / f"data/raw/{SD}"
F = Transformer.from_crs(4326, 3005, always_xy=True).transform
B = Transformer.from_crs(3005, 4326, always_xy=True).transform
CITY = {40: "New Westminster", 37: "Delta"}[SD]
norm = lambda s: re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
                        .replace("ecole", "").replace("elementary", ""))
schools = province.schools(SD, "elementary")
by_norm = {norm(s["name"]): s for s in schools}


def school_of(label):
    nm = re.sub(r"^[K\d]+\s*-\s*\d+\s+", "", label.replace("\xa0", " ")).strip()
    s = by_norm.get(norm(nm))
    if not s:
        raise SystemExit(f"no school in the register for locator name {nm!r}")
    return s["name"]


pts = []   # (lon, lat, school, source)
for r in csv.DictReader(open(D / "locator_answers.csv")):
    if not r["elementary"]:
        continue
    sch = school_of(r["elementary"])
    street = r["street"].title()
    for n in sorted({int(r["from"]), int(r["to"])}):
        g = geocode(f"{n} {street}, {CITY}, BC")
        if g["status"] == "ok":
            pts.append((g["lon"], g["lat"], sch, f"{n} {street}"))
        else:
            print(f"  not placed: {n} {street} ({g['status']}, score {g.get('score')})")
# one geocoded position for answers of two schools (a large parcel with several addresses): it cannot say which side it is on
from collections import defaultdict
at = defaultdict(set)
for lon, lat, sch, _ in pts:
    at[(round(lon, 6), round(lat, 6))].add(sch)
clash = {k for k, v in at.items() if len(v) > 1}
for lon, lat, sch, src in pts:
    if (round(lon, 6), round(lat, 6)) in clash:
        print(f"  dropped (shared position, schools disagree): {src} -> {sch}")
pts = [x for x in pts if (round(x[0], 6), round(x[1], 6)) not in clash]
pts += [(s["lon"], s["lat"], s["name"], "school site") for s in schools]
json.dump([[lon, lat, sch] for lon, lat, sch, _ in pts], open(D / "locator_points.json", "w"))

land = province.district_geom(SD).intersection(province.land_mask())
_rivers = [shape(f["geometry"]) for f in json.load(open(ROOT / "data/raw/basemap/metro/rivers.json"))["features"]]
land = land.difference(unary_union([r for r in _rivers if r.intersects(land)]).buffer(0))   # rivers are not catchment lines
land = transform(F, land).buffer(0)
P = [Point(*F(lon, lat)) for lon, lat, _, _ in pts]
seen, uniq = {}, []
for p, (_, _, sch, _) in zip(P, pts):   # two answers at one spot for different schools: keep both but nudge apart
    k = (round(p.x), round(p.y))
    if k in seen and seen[k] != sch:
        p = Point(p.x + 1, p.y + 1)
    seen[k] = sch
    uniq.append((p, sch))
cells = voronoi_diagram(MultiPoint([p for p, _ in uniq]), envelope=land.envelope.buffer(2000))
areas = {}
for c in cells.geoms:
    sch = next(s for p, s in uniq if c.contains(p) or c.distance(p) < 1e-6)
    areas.setdefault(sch, []).append(c)
feats = []
for sch, cs in sorted(areas.items()):
    g = unary_union(cs).intersection(land)
    feats.append({"type": "Feature", "properties": {"school": sch}, "geometry": mapping(transform(B, g))})
json.dump({"type": "FeatureCollection", "features": feats}, open(D / "located_elementary.geojson", "w"))
n_ans = len(pts) - len(schools)
print(f"SD{SD}: {n_ans} answered addresses placed, {len(feats)} schools; areas km2:",
      {f["properties"]["school"]: round(transform(F, shape(f["geometry"])).area / 1e6, 2) for f in feats})
