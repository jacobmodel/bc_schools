"""Combine per-school traced areas (one GeoJSON per school map, property School) into one layer.

Separate maps rarely meet exactly: where two traced areas overlap, the overlap goes to whichever of the two
schools is nearer. Usage: python3 scripts/tracing/assemble_traced.py SD out.geojson in1.geojson [in2.geojson ...]"""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import ROOT
import json, sys
from pathlib import Path
from shapely.geometry import shape, mapping, Point
from shapely.ops import unary_union, voronoi_diagram
from shapely.geometry import MultiPoint

sd, outp, ins = int(sys.argv[1]), sys.argv[2], sys.argv[3:]
S = {s["name"]: s for s in json.load(open(ROOT / "data/build/schools.json")) if s["sd"] == sd}
items = []
for p in ins:
    for f in json.load(open(p))["features"]:
        g = shape(f["geometry"]).buffer(0)
        if not g.is_empty:
            items.append((f["properties"]["School"], g, f["properties"]))
names = [n for n, _, _ in items]
pts = MultiPoint([(S[n]["lon"], S[n]["lat"]) for n in names])
cells = voronoi_diagram(pts, envelope=unary_union([g for _, g, _ in items]).envelope.buffer(0.5))
cell_of = {}
for c in cells.geoms:
    for n in names:
        if c.contains(Point(S[n]["lon"], S[n]["lat"])):
            cell_of[n] = c
out = []
for i, (n, g, props) in enumerate(items):
    others = unary_union([h for j, (_, h, _) in enumerate(items) if j != i])
    own = g.difference(others)                                   # nobody else claims it
    shared = g.intersection(others).intersection(cell_of[n])     # claimed twice: the nearer school keeps it
    gg = unary_union([own, shared]).buffer(0)
    out.append({"type": "Feature", "geometry": mapping(gg), "properties": {"School": n, "fit": {k: props.get(k) for k in ("scale_m_per_px", "z", "road_hit")}}})
    print(f"  {n:<34} {gg.area * 111 * 111 * 0.64:8.2f} km2~")
json.dump({"type": "FeatureCollection", "features": out}, open(outp, "w"))
