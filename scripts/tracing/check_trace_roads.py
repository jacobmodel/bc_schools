"""How well traced catchment lines sit on roads: for each level, sample the internal lines every 20 m and measure
the distance to the nearest road (basemap roads of the given regions). Lines along roads should be within ~15 m;
lines along property lines or creeks are far from any road and show as a second group.
Usage: python3 scripts/tracing/check_trace_roads.py SD region [region ...]"""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import proj, ROOT
import json, sys
from pathlib import Path
import numpy as np
from shapely.geometry import shape
from shapely.ops import unary_union, transform
from shapely.strtree import STRtree
sd, regions = int(sys.argv[1]), sys.argv[2:]
T = proj(4326, 26910)
roads = [transform(T, shape(f["geometry"])) for r in regions for f in json.load(open(ROOT / "data/raw/basemap" / r / "roads.json"))["features"]]
tree = STRtree(roads)
for lv in ("elementary", "middle", "secondary"):
    p = ROOT / f"data/raw/{sd}/traced_{lv}.geojson"
    if not p.exists():
        continue
    gs = [transform(T, shape(f["geometry"]).buffer(0)) for f in json.load(open(p))["features"]]
    L = unary_union([g.boundary for g in gs]).difference(unary_union(gs).boundary.buffer(30))
    pts = [L.interpolate(t) for t in np.arange(0, L.length, 20)]
    d = np.array([q.distance(roads[tree.nearest(q)]) for q in pts])
    on = d[d < 30]
    print(f"SD{sd} {lv}: {len(gs)} areas, {L.length / 1000:.0f} km of internal line; {(d < 30).mean() * 100:.0f}% follows a road, "
          f"sitting a median {np.median(on):.1f} m from it (90th pct {np.percentile(on, 90):.1f} m)")
