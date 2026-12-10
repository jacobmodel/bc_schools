"""West Vancouver (SD45): tighten the 2018 hand-traced catchments and add the two one-school communities.

1. The 2018 trace was placed by an affine fit to 14 school locations (RMS ~55 m). Most of its internal lines run
   along streets, so refit that affine against the road network: iteratively match line samples to the nearest
   road within a shrinking radius and solve the least-squares affine (an ICP). Report the road offset before/after.
2. Bowen Island Community School and Lions Bay School are each the only school in their municipality; their
   catchments are the municipal boundaries (BC Administrative Boundaries).
Writes data/raw/45/wv_catchments.geojson (key field: key)."""
import json
from pathlib import Path
import numpy as np
from shapely.geometry import shape, mapping
from shapely.ops import unary_union, transform
from shapely.strtree import STRtree
from shapely import affinity
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
F = Transformer.from_crs(4326, 26910, always_xy=True).transform
B = Transformer.from_crs(26910, 4326, always_xy=True).transform
src = json.load(open(ROOT / "data/raw/45/west_van_catchments_approx.geojson"))
polys = [transform(F, shape(f["geometry"]).buffer(0)) for f in src["features"]]
roads = [transform(F, shape(f["geometry"])) for f in json.load(open(ROOT / "data/raw/basemap/metro/roads.json"))["features"]]
area = unary_union(polys).buffer(500)
roads = [r for r in roads if r.intersects(area)]
tree = STRtree(roads)

lines = unary_union([p.boundary for p in polys]).difference(unary_union(polys).boundary.buffer(40))  # internal lines
pts = np.array([lines.interpolate(t).coords[0] for t in np.arange(0, lines.length, 15)])


def nearest(P):
    out, d = [], []
    from shapely.geometry import Point
    for x, y in P:
        q = Point(x, y); r = roads[tree.nearest(q)]; c = r.interpolate(r.project(q))
        out.append(c.coords[0]); d.append(q.distance(c))
    return np.array(out), np.array(d)


def stats(P):
    _, d = nearest(P); on = d[d < 30]
    return np.median(on), (d < 30).mean(), (d < 12).mean()


print("before: median road offset %.1f m on road-following lines, %.0f%% within 30 m, %.0f%% within 12 m" % (lambda s: (s[0], s[1] * 100, s[2] * 100))(stats(pts)))
A = np.eye(3)
P = pts.copy()
for radius in (120, 90, 70, 50, 40, 30, 25, 20, 20, 20):
    Q, d = nearest(P)
    m = d < radius
    X = np.c_[pts[m], np.ones(m.sum())]
    sol, *_ = np.linalg.lstsq(X, Q[m], rcond=None)  # affine from the ORIGINAL points, so errors do not compound
    A = np.r_[sol.T, [[0, 0, 1]]]
    P = (np.c_[pts, np.ones(len(pts))] @ A.T)[:, :2]
a, b, c, d_, e, f = A[0, 0], A[0, 1], A[1, 0], A[1, 1], A[0, 2], A[1, 2]
print("refit affine: scale %.4f/%.4f, shift %.1f, %.1f m" % (np.hypot(a, c), np.hypot(b, d_), e - (a - 1) * 0, f))
print("after:  median road offset %.1f m on road-following lines, %.0f%% within 30 m, %.0f%% within 12 m" % (lambda s: (s[0], s[1] * 100, s[2] * 100))(stats(P)))
moved = [affinity.affine_transform(p, [a, b, c, d_, e, f]) for p in polys]
shift = np.median(np.hypot(*(P - pts).T))
print("median move %.0f m" % shift)

# 3. local snap: where a line runs along a road (within 25 m and roughly parallel), put it on the road.
#    The same rule maps the same coordinates the same way, so edges two catchments share stay shared.
from shapely.geometry import Point, Polygon, MultiPolygon, LineString
def snap_ring(coords):
    ring = LineString(coords)
    dense = [ring.interpolate(t).coords[0] for t in np.arange(0, ring.length, 8)] + [coords[-1]]
    out = []
    for i, (x, y) in enumerate(dense):
        q = Point(x, y); r = roads[tree.nearest(q)]; t = r.project(q); c = r.interpolate(t)
        if q.distance(c) < 25:
            x0, y0 = dense[max(0, i - 2)]; x1, y1 = dense[min(len(dense) - 1, i + 2)]
            ra, rb = r.interpolate(max(0, t - 15)).coords[0], r.interpolate(min(r.length, t + 15)).coords[0]
            v1 = np.array([x1 - x0, y1 - y0]); v2 = np.array([rb[0] - ra[0], rb[1] - ra[1]])
            cos = abs(v1 @ v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-9)
            if cos > 0.9:  # within ~25 degrees: the line follows this road
                out.append(c.coords[0]); continue
        out.append((x, y))
    return out
def snap(g):
    parts = []
    for p in getattr(g, "geoms", [g]):
        parts.append(Polygon(snap_ring(list(p.exterior.coords)), [snap_ring(list(h.coords)) for h in p.interiors]).buffer(0))
    return unary_union(parts).simplify(1.0)
import os
if not os.environ.get("SNAP"):   # tried: it lifts the median but drags some lines onto the wrong nearby road
    moved_snapped = None         # (lanes, parallel streets) and pulls shared edges apart; off by default
else:
    moved = [snap(g) for g in moved]
L2 = unary_union([p.boundary for p in moved]).difference(unary_union(moved).boundary.buffer(40))
P2 = np.array([L2.interpolate(t).coords[0] for t in np.arange(0, L2.length, 15)])
print("after snapping: median road offset %.1f m on road-following lines, %.0f%% within 30 m, %.0f%% within 12 m" % (lambda s: (s[0], s[1] * 100, s[2] * 100))(stats(P2)))
ov = sum(moved[i].intersection(moved[j]).area for i in range(len(moved)) for j in range(i + 1, len(moved)))
print("overlap between catchments after snapping: %.0f m2" % ov)

feats = [{"type": "Feature", "properties": dict(fp["properties"], source="Hand-traced from the West Vancouver Schools boundary map (~2018), refit to the road network"),
          "geometry": mapping(transform(B, g))} for fp, g in zip(src["features"], moved)]
for f in json.load(open(ROOT / "data/raw/45/bowen_lionsbay.json"))["features"]:
    nm = f["properties"]["ADMIN_AREA_ABBREVIATION"]
    key = {"Bowen Island": "BOWEN ISLAND COMMUNITY", "Lions Bay": "LIONS BAY"}[nm]
    feats.append({"type": "Feature", "properties": {"key": key, "name": nm, "source": f"The only school in {f['properties']['ADMIN_AREA_NAME']}: its municipal boundary"},
                  "geometry": f["geometry"]})
json.dump({"type": "FeatureCollection", "features": feats}, open(ROOT / "data/raw/45/wv_catchments.geojson", "w"))
print("wrote", len(feats), "areas")
