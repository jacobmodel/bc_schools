"""SD19 Revelstoke: elementary catchments from the district's written rules (Attendance Areas and Catchment Zones page):
  Arrow Heights: all areas south of the Illecillewaet River.
  Begbie View: between the Trans-Canada Highway and the Columbia River, the Illecillewaet as its southern boundary.
  Columbia Park: north of the Trans-Canada Highway (Alpine Lane, Johnson Heights and all areas east), and west of the Columbia.
Within ~12 km of town the land is cut by the Freshwater Atlas Columbia and Illecillewaet river polygons and the Digital
Road Atlas Trans-Canada Highway, and each piece is named by the rule it falls under. Writes data/raw/19/elementary_rules.geojson."""
import json, sys
from pathlib import Path
from shapely.geometry import shape, mapping, Point, box
from shapely.ops import unary_union, transform
from pyproj import Transformer
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import province
T = Transformer.from_crs(4326, 26911, always_xy=True).transform
B = Transformer.from_crs(26911, 4326, always_xy=True).transform
src = ROOT / "data/raw/basemap/sd19"
riv = json.load(open(src / "rivers.json"))["features"]
named = lambda n: unary_union([transform(T, shape(f["geometry"])).buffer(0) for f in riv if n in (f["properties"].get("GNIS_NAME_1") or "")])
streams = json.load(open(ROOT / "data/raw/19/fwa_streams_columbia_illecillewaet.json"))["features"]   # FWA stream network centrelines
line = lambda n: unary_union([transform(T, shape(f["geometry"])) for f in streams if f["properties"]["GNIS_NAME"] == n]).buffer(12)
columbia = unary_union([named("Columbia River"), line("Columbia River")])
illec = unary_union([named("Illecillewaet River"), line("Illecillewaet River")])
tch = unary_union([transform(T, shape(f["geometry"])) for f in json.load(open(src / "roads.json"))["features"]
                   if (f["properties"].get("ROAD_NAME_FULL") or "").startswith("Trans-Canada Hwy")]).buffer(15)
from shapely.geometry import LineString
from shapely.ops import nearest_points
# the Columbia River bridge carries another name in the road data, leaving a ~230 m gap in the highway:
# join the highway's pieces to each other, nearest point to nearest point
parts = list(getattr(tch, "geoms", [tch]))
while len(parts) > 1:
    a = parts.pop(0)
    b = min(parts, key=a.distance)
    parts.remove(b)
    parts.append(unary_union([a, b, LineString(nearest_points(a, b)).buffer(15)]))
tch = parts[0]
S = {s["name"]: transform(T, Point(s["lon"], s["lat"])) for s in province.schools(19, "elementary")}
AH, BV, CP = "Arrow Heights Elementary", "Begbie View Elementary", "Columbia Park Elementary"
town = S[BV]
win = town.buffer(12000)
land = transform(T, province.district_geom(19)).intersection(win)
# the highway stops short of the window edge east of town: run each loose end on to the nearest river or the window's edge
from shapely.ops import linemerge
raw = linemerge(unary_union([transform(T, shape(f["geometry"])) for f in json.load(open(src / "roads.json"))["features"]
                             if (f["properties"].get("ROAD_NAME_FULL") or "").startswith("Trans-Canada Hwy")]))
stops = unary_union([illec, columbia, win.exterior.buffer(1)])
for l in getattr(raw, "geoms", [raw]):
    for e in (Point(l.coords[0]), Point(l.coords[-1])):
        if tch.difference(e.buffer(60)).distance(e) > 30 and win.contains(e) and stops.distance(e) < 3000:   # a true end of the highway
            tch = tch.union(LineString(nearest_points(stops, e)[::-1]).buffer(15))
def parts(g): return list(getattr(g, "geoms", [g]))
def side(g, pt):          # the component of g that holds pt, and the rest
    ps = parts(g); a = next(p for p in ps if p.distance(pt) < 1); return a, unary_union([p for p in ps if p is not a])
east, west = side(land.difference(columbia.buffer(2)), S[AH])
south, north = side(east.difference(illec.buffer(2)), S[AH])
bv, cp_north = side(north.difference(tch), S[BV])
areas = {AH: south, BV: bv, CP: unary_union([west, cp_north])}
for n, g in areas.items():
    print(f"{n:28s} {g.area/1e6:7.2f} km2  school inside: {g.buffer(5).contains(S[n])}")
feats = [{"type": "Feature", "geometry": mapping(transform(B, g.buffer(0))), "properties": {"School": n, "Note": note}}
         for (n, g), note in zip(areas.items(), ["District's rule: all areas south of the Illecillewaet River.",
             "District's rule: between the Trans-Canada Highway and the Columbia River, with the Illecillewaet River as the southern boundary.",
             "District's rule: north of the Trans-Canada Highway (Alpine Lane, Johnson Heights and all areas east), and all areas west of the Columbia River."])]
json.dump({"type": "FeatureCollection", "features": feats}, open(ROOT / "data/raw/19/elementary_rules.geojson", "w"))
