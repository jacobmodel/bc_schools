"""SD58 Merritt: Collettville and Diamond Vale from the district's map in town (traced, data/raw/58/traced_merritt_town.geojson),
extended beyond the map's town frame by nearest-school areas computed with all Merritt-area elementary schools, so
Bench and Nicola Canford (left to province.py's nearest-school areas) do not take land south or east of town that the
district's overview gives to Collettville and Diamond Vale. Writes data/raw/58/merritt_elementary.geojson."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import ROOT
import json, sys
from pathlib import Path
from shapely.geometry import shape, mapping, Point, MultiPoint
from shapely.ops import unary_union, voronoi_diagram
import province
dg = province.district_geom(58)
sch = province.schools(58, "elementary")
cells = voronoi_diagram(MultiPoint([(s["lon"], s["lat"]) for s in sch]), envelope=dg.envelope.buffer(0.2))
cell = {s["name"]: next(c for c in cells.geoms if c.contains(Point(s["lon"], s["lat"]))).intersection(dg) for s in sch}
town = {f["properties"]["School"]: shape(f["geometry"]).buffer(0) for f in json.load(open(ROOT / "data/raw/58/traced_merritt_town.geojson"))["features"]}
tu = unary_union(list(town.values()))
feats = []
for n, g in town.items():
    full = unary_union([g, cell[n].difference(tu)]).buffer(0)
    feats.append({"type": "Feature", "geometry": mapping(full), "properties": {"School": n,
                  "Note": "In town the line is traced from the district's map; outside town the area is approximate (nearest school)."}})
    print(n, round(g.area * 111 * 71.4, 2), "km2 traced ->", round(full.area * 111 * 71.4, 1), "km2")
json.dump({"type": "FeatureCollection", "features": feats}, open(ROOT / "data/raw/58/merritt_elementary.geojson", "w"))
