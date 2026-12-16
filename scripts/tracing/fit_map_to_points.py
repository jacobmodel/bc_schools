"""Place a map image from control points (pixel <-> known lon/lat, e.g. school flags drawn at schools' locations):
least-squares similarity transform (scale, rotation, shift) to UTM, written in fit_map_to_roads.py's format.

Usage: python3 scripts/tracing/fit_map_to_points.py points.json out_fit.json [check.png image.png roads.json]
  points.json: [[u, v, lon, lat, "label"], ...]  (zone from the first point's longitude)
Prints each point's residual in metres."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import proj
import json, sys
import numpy as np

pts = json.load(open(sys.argv[1]))
zone = int((pts[0][2] + 180) // 6) + 1
epsg = 26900 + zone
T = proj(4326, epsg)
uv = np.array([[p[0], p[1]] for p in pts], float)
xy = np.array([T(p[2], p[3]) for p in pts])
# x = a*u - b*v + c ; y = -b*u - a*v + d   (similarity with image v pointing down)
A = []; rhs = []
for (u, v), (x, y) in zip(uv, xy):
    A.append([u, -v, 1, 0]); rhs.append(x)
    A.append([-v, -u, 0, 1]); rhs.append(y)
a, b, c, d = np.linalg.lstsq(np.array(A), np.array(rhs), rcond=None)[0]
M = [a, -b, c, -b, -a, d]
import os
if os.environ.get("AFFINE"):      # 6 parameters (x and y scales may differ, e.g. a screenshot stretched on a page); needs 4+ points
    G = np.c_[uv, np.ones(len(uv))]
    ax = np.linalg.lstsq(G, xy[:, 0], rcond=None)[0]; ay = np.linalg.lstsq(G, xy[:, 1], rcond=None)[0]
    M = [*ax, *ay]; a, b, c, d = M[0], -M[1], M[2], M[5]
res = []
for (u, v), (x, y), p in zip(uv, xy, pts):
    px, py = M[0] * u + M[1] * v + M[2], M[3] * u + M[4] * v + M[5]
    res.append(np.hypot(px - x, py - y)); print(f"{p[4]:32s} {res[-1]:6.0f} m")
s = float(np.hypot(a, b)); ang = float(np.degrees(np.arctan2(b, a)))
print(f"scale {s:.2f} m/px, rotation {ang:+.2f} deg, median residual {np.median(res):.0f} m")
json.dump({"px_to_utm": [float(v) for v in M], "crs": f"EPSG:{epsg}", "m_per_px": s, "rotation_deg": ang,
           "points": pts, "median_residual_m": float(np.median(res))}, open(sys.argv[2], "w"), indent=1)
if len(sys.argv) > 5:
    from PIL import Image
    from shapely.geometry import shape
    from shapely.ops import transform
    im = Image.open(sys.argv[4]).convert("RGB"); W, H = im.size; px = im.load()
    inv = np.linalg.inv(np.array([M[:3], M[3:], [0, 0, 1]]))
    for f in json.load(open(sys.argv[5]))["features"]:
        g = transform(T, shape(f["geometry"]))
        for ln in getattr(g, "geoms", [g]):
            q = np.asarray(ln.coords)
            for i in range(len(q) - 1):
                for t in np.linspace(0, 1, 10):
                    u, v, _ = inv @ [*(q[i] * (1 - t) + q[i + 1] * t), 1]
                    if 0 <= u < W and 0 <= v < H: px[int(u), int(v)] = (255, 0, 0)
    im.save(sys.argv[3])
