"""Refine a map placement (fit json from fit_map_to_points.py or fit_map_to_roads.py) by pulling the image's road
pixels onto BC Digital Road Atlas roads: minimise the mean (capped) distance from each image road pixel, mapped to
the ground, to the nearest real road, over a full affine transform, starting from the given fit.

Usage: python3 scripts/tracing/refine_fit_roads.py image.png fit.json roads.json out_fit.json [check.png]
  env: GREY=lo,hi (road grey levels, default 100,180)  CROP=x0,y0,x1,y1  CAP=metres (default 60)"""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import proj
import json, os, sys
import numpy as np
from PIL import Image
from scipy import ndimage, optimize
from shapely.geometry import shape
from shapely.ops import transform
from rasterio import features
from affine import Affine

png, fitp, roadp, outp = sys.argv[1:5]
fit = json.load(open(fitp)); epsg = int(fit.get("crs", "EPSG:26910").split(":")[1])
T = proj(4326, epsg)
rgb = np.asarray(Image.open(png).convert("RGB")).astype(int); H, W, _ = rgb.shape
lo, hi = (int(x) for x in os.environ.get("GREY", "100,180").split(","))
r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
m = (abs(r - g) < 12) & (abs(g - b) < 12) & (r >= lo) & (r <= hi)
x0, y0, x1, y1 = (int(v) for v in os.environ.get("CROP", f"0,0,{W},{H}").split(","))
keep = np.zeros_like(m); keep[y0:y1, x0:x1] = True; m &= keep
vs, us = np.nonzero(m)
if len(us) > 40000:
    k = np.random.default_rng(0).choice(len(us), 40000, replace=False); us, vs = us[k], vs[k]
M0 = np.array(fit["px_to_utm"], float)
gx = M0[0] * us + M0[1] * vs + M0[2]; gy = M0[3] * us + M0[4] * vs + M0[5]
pad = 500; cell = float(os.environ.get("CELL", 3))
bx0, by1 = gx.min() - pad, gy.max() + pad
nx, ny = int((gx.max() + pad - bx0) / cell), int((by1 - (gy.min() - pad)) / cell)
tf = Affine(cell, 0, bx0, 0, -cell, by1)
roads = [transform(T, shape(f["geometry"])) for f in json.load(open(roadp))["features"]
         if f["properties"].get("ROAD_CLASS") not in ("trail", "ferry", "water", "proposed", "resource", "restricted", "recreation")]
rr = features.rasterize([(q, 1) for q in roads], out_shape=(ny, nx), transform=tf, all_touched=True)
dist = ndimage.distance_transform_edt(rr == 0) * cell
CAP = float(os.environ.get("CAP", 60))
def cost(p):
    X = p[0] * us + p[1] * vs + p[2]; Y = p[3] * us + p[4] * vs + p[5]
    cc = ((X - bx0) / cell); rw = ((by1 - Y) / cell)
    d = ndimage.map_coordinates(dist, [rw, cc], order=1, mode="constant", cval=CAP)
    return float(np.minimum(d, CAP).mean())
c0 = cost(M0)
if os.environ.get("SIMILARITY"):        # only scale (within +-20%), rotation and shift: an affine fit can collapse
    s0 = float(np.hypot(M0[0], M0[3])); a0 = float(np.arctan2(M0[3], M0[0]))
    cu, cv = float(us.mean()), float(vs.mean())
    X0 = M0[0] * cu + M0[1] * cv + M0[2]; Y0 = M0[3] * cu + M0[4] * cv + M0[5]
    def mk(q):
        sc = s0 * np.exp(np.clip(q[0], -0.2, 0.2)); a = a0 + q[1]
        c_, s_ = sc * np.cos(a), sc * np.sin(a)          # x = c u - s v ... ; y = s u + c v ... with v flipped
        A = np.array([c_, s_, 0, s_, -c_, 0], float)
        A[2] = X0 + q[2] - (A[0] * cu + A[1] * cv); A[5] = Y0 + q[3] - (A[3] * cu + A[4] * cv)
        return A
    best = optimize.minimize(lambda q: cost(mk(q)), np.zeros(4), method="Powell", options={"xtol": 1e-4, "maxfev": 6000})
    M = mk(best.x)
else:
    scale = np.array([abs(M0[0]) * 0.02, abs(M0[0]) * 0.02, 50, abs(M0[0]) * 0.02, abs(M0[0]) * 0.02, 50])
    bnd = float(os.environ.get("BOUND", 0)) or None   # e.g. 2.5: each term may move by at most 2.5 steps (2% scale, 50 m shift each)
    best = optimize.minimize(lambda q: cost(M0 + q * scale), np.zeros(6), method="Powell", options={"xtol": 1e-3, "maxfev": 4000},
                             bounds=[(-bnd, bnd)] * 6 if bnd else None)
    M = M0 + best.x * scale
print(f"mean road distance: {c0:.1f} m -> {cost(M):.1f} m")
fit2 = dict(fit); fit2["px_to_utm"] = [float(v) for v in M]; fit2["refined_mean_road_distance_m"] = cost(M)
json.dump(fit2, open(outp, "w"), indent=1)
if len(sys.argv) > 5:
    im = Image.fromarray(rgb.astype(np.uint8)); px = im.load()
    inv = np.linalg.inv(np.array([M[:3], M[3:], [0, 0, 1]]))
    for q in roads:
        for ln in getattr(q, "geoms", [q]):
            a = np.asarray(ln.coords)
            for i in range(len(a) - 1):
                for t in np.linspace(0, 1, 10):
                    u, v, _ = inv @ [*(a[i] * (1 - t) + a[i + 1] * t), 1]
                    if 0 <= u < W and 0 <= v < H: px[int(u), int(v)] = (255, 0, 0)
    im.save(sys.argv[5])
