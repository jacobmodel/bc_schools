"""SD5 Cranbrook elementary catchments: the district's 2024 maps (town detail over the wide view) with the board's
approved changes applied in order:
  January 2024: the Gold Creek option area and a strip of Steeples south of 2nd Street North go to Highlands.
  January 2025: Amy Woodland (closed after its June 2024 fire) is split: four in-town zones (divided along
                11 Avenue S) to Steeples, T.M. Roberts, Gordon Terrace and Highlands, its rural area to Pinewood.
Inputs: data/raw/05/work/traced_{town_raw,wide_raw,awes_zones}.geojson and fit_town_refined.json (trace_fill_map.py).
Writes data/raw/05/traced_elementary.geojson."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
import json
from shapely.geometry import shape, mapping, Polygon, Point
from shapely.ops import unary_union
from pyproj import Transformer
W = lambda p: json.load(open("data/raw/05/work/" + p))


def px_poly(fitname, pts):
    f = W(fitname); M = f["px_to_utm"]
    B = Transformer.from_crs(int(f.get("crs", "EPSG:26910").split(":")[1]), 4326, always_xy=True).transform
    return Polygon([B(M[0] * u + M[1] * v + M[2], M[3] * u + M[4] * v + M[5]) for u, v in pts])


town_frame = px_poly("fit_town_refined.json", [(0, 0), (1657, 0), (1657, 933), (0, 933)])
pocket = px_poly("fit_town_refined.json", [(699, 279), (784, 279), (784, 329), (699, 329)])
areas = {}
def add(n, g): areas[n] = unary_union([areas[n], g]) if n in areas else g
for f in W("traced_town_raw.geojson")["features"]:
    add(f["properties"]["school"], shape(f["geometry"]).buffer(0))
for f in W("traced_wide_raw.geojson")["features"]:
    g = shape(f["geometry"]).buffer(0).difference(town_frame)
    if not g.is_empty: add(f["properties"]["school"], g)
areas.pop("unknown", None)
add("Highlands Elementary", areas.pop("Gold Creek option"))
st = areas["Steeples Elementary"]; moved = st.intersection(pocket)
areas["Steeples Elementary"] = st.difference(pocket); add("Highlands Elementary", moved)
print("Steeples strip moved to Highlands: %.3f km2" % (moved.area * 111 * 111 * 0.65))
zones = [(f["properties"]["school"], shape(f["geometry"]).buffer(0)) for f in W("traced_awes_zones.geojson")["features"]]
zu = unary_union([z for _, z in zones])
for n in list(areas): areas[n] = areas[n].difference(zu)
left = areas.pop("AWES town")
print("Amy Woodland town area outside the zones: %.3f km2" % (left.area * 111 * 111 * 0.65))
for n, z in zones: add(n, z)
for piece in getattr(left, "geoms", [left]):
    add(min(zones, key=lambda nz: nz[1].distance(piece))[0], piece)
add("Pinewood Elementary", areas.pop("AWES rural"))
note = {"Highlands Elementary": "Includes the former Gold Creek option area and a strip of Steeples' area south of 2nd Street North (board decision, January 2024), and the east part of Amy Woodland's former area (January 2025).",
        "Steeples Elementary": "Includes the north part of Amy Woodland's former area (January 2025); a strip south of 2nd Street North moved to Highlands in 2024.",
        "T M Roberts Elementary": "Includes the west part of Amy Woodland's former area (January 2025).",
        "Gordon Terrace Elementary": "Includes the south part of Amy Woodland's former area (January 2025).",
        "Pinewood Elementary": "Includes the rural part of Amy Woodland's former area (January 2025)."}
feats = [{"type": "Feature", "properties": {"School": n, **({"Note": note[n]} if n in note else {})}, "geometry": mapping(g.buffer(0.00002, join_style=2).buffer(-0.00002, join_style=2))}
         for n, g in areas.items()]
json.dump({"type": "FeatureCollection", "features": feats}, open("data/raw/05/traced_elementary.geojson", "w"))
sch = {s["name"]: s for s in json.load(open("data/build/schools.json")) if s["sd"] == 5}
for n, g in areas.items():
    s = sch.get(n)
    print(f"{n:32s} {g.area * 111 * 111 * 0.65:8.2f} km2  school inside: {g.contains(Point(s['lon'], s['lat'])) if s else None}")
