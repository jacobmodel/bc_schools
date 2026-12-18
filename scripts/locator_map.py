"""Provisional catchments from School Locator answers alone (for a district with no map to correct, e.g. New Westminster).

Each answered range (data/raw/<sd>/locator_answers.csv) is placed at its two end addresses with the BC Address Geocoder
and labelled with its elementary school; each school's own site is a point for that school too. The district's land is
split between the points (Voronoi), and cells are merged by school. Lines run halfway between two answered addresses
for different schools, so they are only as good as the answers near them: locator_streets.py MAP=<this output> then
ranks the streets that would test the lines still far from any answer.

Usage: python3 scripts/locator_map.py 40   ->  data/raw/40/locator_points.json, data/raw/40/located_elementary.geojson
LEVEL=secondary|middle|french: the same from the answers' Secondary / Middle / French immersion (K-5) school (detail column)
  -> locator_points_<level>.json, located_<level>.geojson"""
from common import proj, ROOT
import csv, json, os, re, sys, unicodedata
from pathlib import Path
from shapely.geometry import shape, mapping, Point, MultiPoint
from shapely.ops import transform, unary_union, voronoi_diagram
import province
from geocode import geocode
from locator_cfg import cfg, catchment_schools, all_public, land_ll

SD = int(sys.argv[1])
D = ROOT / f"data/raw/{SD}"
F = proj(4326, 3005)
B = proj(3005, 4326)
CITY = cfg(SD)["city"]
norm = lambda s: re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
                        .replace("ecole", "").replace("elementary", "").removesuffix("school"))
LEVEL = os.environ.get("LEVEL", "elementary")
SUF = "" if LEVEL == "elementary" else "_" + LEVEL
schools = catchment_schools(SD, LEVEL)
by_norm = {norm(s["name"]): s for s in all_public(SD)}
by_norm.update({norm(s["name"]): s for s in schools})


def school_of(label):
    first = label.replace("\xa0", " ").split(";")[0]   # "K - 3 Cypress Park Primary; 4 - 7 West Bay Elementary": the Kindergarten school
    nm = re.sub(r"^[K\d]+\s*-\s*\d+\s+", "", first).strip()
    nm = cfg(SD).get("aliases", {}).get(nm, nm)
    s = by_norm.get(norm(nm))
    if not s:
        raise SystemExit(f"no school in the register for locator name {nm!r}")
    return s["name"]


pts = []   # (lon, lat, school, source)
def label_of(r):
    """The answer's school at this level: the elementary column, or the first school the locator lists under Middle / Secondary."""
    if LEVEL == "elementary":
        return r["elementary"]
    try:
        d = json.loads(r.get("detail") or "{}")
    except ValueError:
        return ""
    if LEVEL == "french":   # the locator lists the immersion schools after the English secondary: the K-5 one
        return next((x for x in (d.get("Secondary") or [])[1:] if x.replace("\xa0", " ").startswith("K")), "")
    return (d.get(LEVEL.title()) or [""])[0]


for r in csv.DictReader(open(D / "locator_answers.csv")):
    if not label_of(r):
        continue
    sch = school_of(label_of(r))
    street, _, city = r["street"].partition("|")   # "STREET|CITY" in districts that span several cities
    street, city = street.title(), (city.title() or CITY)
    for n in sorted({int(r["from"]), int(r["to"])}):
        g = geocode(f"{n} {street}, {city}, BC")
        if g["status"] == "ok":
            pts.append((g["lon"], g["lat"], sch, f"{n} {street}"))
        else:
            print(f"  not placed: {n} {street} ({g['status']}, score {g.get('score')})")
# whole-street answers (a street with one address range: the locator shows the result directly, no house numbers):
# placed at the middle of the named street in the road atlas, inside the district
_ws = D / "locator_whole_streets.csv"
if _ws.exists():
    from shapely.ops import unary_union as _uu
    from locator_cfg import region as _region
    _rd = json.load(open(ROOT / f"data/raw/basemap/{_region(SD)}/roads.json"))["features"]
    _dist = province.district_geom(SD)
    _mp = ROOT / f"data/raw/basemap/{_region(SD)}/municipalities.json"
    _munis = {f["properties"].get("ADMIN_AREA_ABBREVIATION", "").lower(): shape(f["geometry"])
              for f in (json.load(open(_mp))["features"] if _mp.exists() else [])}
    for r in csv.DictReader(open(_ws)):
        if LEVEL == "secondary":   # whole-street rows record the secondary only in the note
            m_ = re.search(r"Secondary: (.+?)(?:\. Early|\.?$)", r.get("note", ""))
            nm_ = re.split(r" \(|,| then ", m_.group(1))[0].strip() if m_ else ""
            r = {**r, "secondary_label": (nm_ if nm_.endswith("Secondary") else nm_ + " Secondary") if nm_ else ""}
        if LEVEL == "french":   # "Early French immersion: Panorama Heights (elem), ..."
            m_ = re.search(r"French immersion: ([^(,]+?) \(elem\)", r.get("note", ""))
            r = {**r, "french_label": m_.group(1).strip() if m_ else ""}
        lab = {"elementary": r["elementary"], "middle": r.get("middle", ""), "secondary": r.get("secondary_label", ""),
               "french": r.get("french_label", "")}[LEVEL]
        if not lab:
            continue
        area = _munis.get((r.get("city") or "").lower(), _dist)   # optional city column: that municipality only
        g = _uu([shape(f["geometry"]) for f in _rd if f["properties"].get("ROAD_NAME_FULL") == r["street"]
                 and shape(f["geometry"]).intersects(_dist) and shape(f["geometry"]).intersects(area)])
        if g.is_empty:
            print(f"  not placed (no such street in the district): {r['street']}"); continue
        m = g.interpolate(0.5, normalized=True) if g.geom_type == "LineString" else g.centroid
        pts.append((m.x, m.y, school_of(lab), r["street"] + " (whole street)"))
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
json.dump([[lon, lat, sch] for lon, lat, sch, _ in pts], open(D / f"locator_points{SUF}.json", "w"))

land = transform(F, land_ll(SD)).buffer(0)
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
json.dump({"type": "FeatureCollection", "features": feats}, open(D / f"located_{LEVEL}.geojson", "w"))
n_ans = len(pts) - len(schools)
print(f"SD{SD}: {n_ans} answered addresses placed, {len(feats)} schools; areas km2:",
      {f["properties"]["school"]: round(transform(F, shape(f["geometry"])).area / 1e6, 2) for f in feats})
