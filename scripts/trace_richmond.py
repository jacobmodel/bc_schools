"""Trace Richmond (SD38) elementary catchments from the district's 2026-27 PDF map (raster).
1. Georeference: road intersections in the image (refined automatically near a first guess) vs the same
   intersections in BC's Digital Road Atlas -> affine pixel -> UTM 10N.
2. Segment: strip text/roads/lines, fill colour per pixel, connected regions, seeded by BCGW school points.
3. Polygonize, simplify, write data/raw/38/richmond_traced.geojson (quality: traced).
Run: python3 scripts/trace_richmond.py [--check]"""
import json, sys
import numpy as np
from PIL import Image
from pyproj import Transformer
from shapely.geometry import shape, LineString, MultiLineString, Point
from shapely.ops import unary_union, linemerge
from common import RAW, BUILD

IMG = RAW / "38" / "rich_100.png"   # 100 dpi render of the PDF (3600 x 2400)
NS = {"No 1 Rd": 283, "Railway Ave": 338, "No 2 Rd": 390, "Gilbert Rd": 440, "No 3 Rd": 497, "Garden City Rd": 545,
      "No. 4 Rd": 603, "Shell Rd": 662, "No 5 Rd": 710, "No 6 Rd": 815, "No 7 Rd": 928, "No 8 Rd": 1038, "No 9 Rd": 1152}
EW = {"Cambie Rd": 291, "Westminster Hwy": 397, "Granville Ave": 459, "Blundell Rd": 513, "Francis Rd": 560,
      "Williams Rd": 616, "Steveston Hwy": 665}
S40 = 2.5
EXTRA_SEEDS = {"City Centre Elementary": (1325, 812)}  # pixel position (100 dpi) of the school flag on the map  # first-guess label positions were read at 40 dpi
TO_UTM = Transformer.from_crs(4326, 32610, always_xy=True)
TO_LL = Transformer.from_crs(32610, 4326, always_xy=True)


def road_lines():
    want = set(NS) | set(EW)
    acc = {}
    for f in json.load(open(RAW / "basemap" / "metro" / "roads.json"))["features"]:
        n = f["properties"]["ROAD_NAME_FULL"]
        if n in want and f["geometry"]:
            c = f["geometry"]["coordinates"]
            if all(-123.25 < x < -122.95 and 49.08 < y < 49.21 for x, y in c):
                acc.setdefault(n, []).append(LineString([TO_UTM.transform(x, y) for x, y in c]))
    return {k: unary_union(v) for k, v in acc.items()}


def gcps(roads):
    pts = []
    for a, xg in NS.items():
        for b, yg in EW.items():
            if a in roads and b in roads:
                i = roads[a].intersection(roads[b])
                if i.is_empty:
                    continue
                p = i if i.geom_type == "Point" else list(getattr(i, "geoms", [i]))[0].centroid
                pts.append((a, b, xg * S40, yg * S40, p.x, p.y))
    return pts


def fit(px, py, X, Y):
    A = np.c_[px, py, np.ones(len(px))]
    cx, *_ = np.linalg.lstsq(A, X, rcond=None)
    cy, *_ = np.linalg.lstsq(A, Y, rcond=None)
    return cx, cy


if __name__ == "__main__" and len(sys.argv) == 1:
    roads = road_lines()
    print({k: round(v.length) for k, v in roads.items()})
    G = gcps(roads)
    px, py, X, Y = (np.array([g[i] for g in G]) for i in (2, 3, 4, 5))
    cx, cy = fit(px, py, X, Y)
    r = np.hypot(np.c_[px, py, np.ones(len(px))] @ cx - X, np.c_[px, py, np.ones(len(px))] @ cy - Y)
    print(len(G), "gcps; first-guess RMS", round(float(np.sqrt((r ** 2).mean()))), "m; m/px", round(float(np.hypot(cx[0], cy[0])), 2))
    json.dump({"cx": cx.tolist(), "cy": cy.tolist()}, open(RAW / "38" / "affine_guess.json", "w"))


def road_likelihood(rgb):
    """Grey road strokes: low saturation, mid value. Returns float map 0..1."""
    from scipy.ndimage import median_filter
    f = rgb.astype(np.float32)
    v = f.mean(2)
    loc = median_filter(v, size=9)
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    ink = ((r > 170) & (g < 110)) | ((b > 150) & (r < 110)) | (v < 70)   # red labels, blue lines, black text
    return ((loc - v > 14) & ~ink).astype(np.float32)


def sample_points(step=8.0):
    pts = []
    for f in json.load(open(RAW / "basemap" / "metro" / "roads.json"))["features"]:
        p = f["properties"]
        if p["ROAD_CLASS"] in ("trail", "water", "ferry", "driveway") or not f["geometry"]:
            continue
        c = f["geometry"]["coordinates"]
        if not all(-123.23 < x < -122.96 and 49.11 < y < 49.20 for x, y in c):
            continue
        l = LineString([TO_UTM.transform(x, y) for x, y in c])
        n = max(2, int(l.length / step))
        pts += [l.interpolate(i / n, normalized=True).coords[0] for i in range(n + 1)]
    return np.array(pts)


def refine():
    from scipy.ndimage import gaussian_filter, map_coordinates
    from scipy.optimize import minimize
    rgb = np.asarray(Image.open(IMG).convert("RGB"))
    R0 = road_likelihood(rgb)
    g = json.load(open(RAW / "38" / "affine_guess.json"))
    cx, cy = np.array(g["cx"]), np.array(g["cy"])
    M = np.array([[cx[0], cx[1]], [cy[0], cy[1]]]); t = np.array([cx[2], cy[2]])
    W = sample_points()
    # parametrise the inverse (UTM -> pixel) as an affine around the guess
    Mi = np.linalg.inv(M); ti = -Mi @ t
    p0 = np.r_[Mi.ravel(), ti]
    def score(p, R):
        A = p[:4].reshape(2, 2); b = p[4:]
        xy = W @ A.T + b
        return -map_coordinates(R, [xy[:, 1], xy[:, 0]], order=1, mode="constant").mean()
    p = p0
    for sig in (6, 3, 1.5):
        R = gaussian_filter(R0, sig)
        scale = np.r_[np.abs(p0[:4]) * 0.01 + 1e-6, 5, 5]
        res = minimize(lambda q: score(p + q * scale, R), np.zeros(6), method="Nelder-Mead",
                       options={"maxiter": 4000, "xatol": 1e-3, "fatol": 1e-6})
        p = p + res.x * scale
        print("sigma", sig, "score", round(-res.fun, 4), "start", round(-score(p0, R), 4))
    A = p[:4].reshape(2, 2); b = p[4:]
    Mf = np.linalg.inv(A); tf = -Mf @ b
    json.dump({"M": Mf.tolist(), "t": tf.tolist()}, open(RAW / "38" / "affine.json", "w"))
    # report the shift vs the guess at the map centre
    c = np.array([1700, 1200])
    print("centre shift (m):", np.round((Mf @ c + tf) - (M @ c + t), 1), "m/px", round(float(np.sqrt(abs(np.linalg.det(Mf)))), 3))
    return Mf, tf


if __name__ == "__main__" and "--refine" in sys.argv:
    refine()


def pix_of(M, t):
    Mi = np.linalg.inv(M)
    def f(lon, lat):
        x, y = TO_UTM.transform(lon, lat)
        return Mi @ (np.array([x, y]) - t)
    return f


def segment():
    import re
    from PIL import ImageDraw
    from scipy import ndimage as ndi
    from skimage.segmentation import watershed
    from skimage.filters import sobel
    a = json.load(open(RAW / "38" / "affine.json")); M, t = np.array(a["M"]), np.array(a["t"])
    P = pix_of(M, t)
    rgb = np.asarray(Image.open(IMG).convert("RGB")).astype(np.int16)
    H, W = rgb.shape[:2]
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    blue = (b > 150) & (r < 90) & (g < 160)
    red = (r > 170) & (g < 110) & (b < 130)
    dark = rgb.mean(2) < 90
    roads = road_likelihood(rgb.astype(np.uint8)) > 0
    ink = ndi.binary_dilation(blue | red | dark | roads, iterations=1)
    # fill every ink pixel with the colour of the nearest non-ink pixel
    _, (iy, ix) = ndi.distance_transform_edt(ink, return_indices=True)
    fill = rgb[iy, ix].astype(np.float32)
    fill = np.stack([ndi.median_filter(fill[..., k], size=7) for k in range(3)], -1)
    # district mask: Richmond municipality (land), projected to pixels
    mun = next(shape(f["geometry"]).buffer(0) for f in json.load(open(RAW / "basemap" / "metro" / "municipalities.json"))["features"]
               if f["properties"]["ADMIN_AREA_ABBREVIATION"] == "Richmond")
    land = unary_union([shape({"type": "Polygon", "coordinates": p}) for p in json.load(open(BUILD / "basemap_metro.json"))["land"]])
    # river channels only (ponds and lakes inside a catchment still belong to it)
    water = unary_union([shape(f["geometry"]).buffer(0) for f in json.load(open(RAW / "basemap" / "metro" / "rivers.json"))["features"]
])
    area = mun.intersection(land).difference(water.buffer(-0.0002))
    mask_img = Image.new("L", (W, H), 0); d = ImageDraw.Draw(mask_img)
    for poly in getattr(area, "geoms", [area]):
        d.polygon([tuple(P(x, y)) for x, y in poly.exterior.coords], fill=1)
        for hole in poly.interiors:
            d.polygon([tuple(P(x, y)) for x, y in hole.coords], fill=0)
    mask = np.asarray(mask_img).astype(bool)
    # edges: colour change of the cleaned fill, plus the blue secondary-catchment lines as hard walls
    edge = sum(sobel(fill[..., k] / 255.0) for k in range(3))
    edge = edge + 2.0 * ndi.binary_dilation(blue, iterations=1)
    # seeds: SD38 public elementary schools
    sch = [s for s in json.load(open(BUILD / "schools.json")) if s["sd"] == 38 and s["category"] == "Public School"
           and not re.search(r"Secondary|Learning|Online|Adult|Program|Virtual|Stretch|Continuing", s["name"])]
    markers = np.zeros((H, W), np.int32)
    seeds = []
    for i, s in enumerate(sch, 1):
        x, y = P(s["lon"], s["lat"])
        xi, yi = int(round(x)), int(round(y))
        if 0 <= xi < W and 0 <= yi < H and mask[yi, xi]:
            markers[max(0, yi - 3):yi + 4, max(0, xi - 3):xi + 4] = i
            seeds.append((i, s, xi, yi))
    # schools on the 2026-27 map that are not yet in the provincial school list: seed at their map label
    for name, (x, y) in EXTRA_SEEDS.items():
        i = len(sch) + 1 + len(seeds)
        markers[y - 3:y + 4, x - 3:x + 4] = i
        seeds.append((i, {"name": name, "id": None}, x, y))
    # Sea Island (airport, Burkeville) has no elementary school on the map: a placeholder seed claims it, then it is dropped
    sx, sy = (int(round(v)) for v in P(-123.18, 49.195))
    markers[sy - 3:sy + 4, sx - 3:sx + 4] = 999
    lab = watershed(edge, markers, mask=mask)
    lab[lab == 999] = 0
    np.savez_compressed(RAW / "38" / "labels.npz", lab=lab.astype(np.uint8))  # labels 0..75: 34.6 MB int32 -> 50 KB
    json.dump([{"i": i, "name": s["name"], "id": s["id"], "x": x, "y": y} for i, s, x, y in seeds], open(RAW / "38" / "seeds.json", "w"))
    Image.fromarray(fill.clip(0, 255).astype(np.uint8)).save(RAW / "38" / "fill.png")
    print(len(sch), "schools,", len(seeds), "seeded inside the map")
    return lab, seeds


if __name__ == "__main__" and "--segment" in sys.argv:
    segment()


def polygonize():
    import cv2
    from shapely.geometry import Polygon, mapping
    from shapely.ops import transform as stransform
    from scipy.ndimage import distance_transform_edt
    a = json.load(open(RAW / "38" / "affine.json")); M, t = np.array(a["M"]), np.array(a["t"])
    lab = np.load(RAW / "38" / "labels.npz")["lab"].astype(np.int32); seeds = json.load(open(RAW / "38" / "seeds.json"))
    to_ll = lambda x, y, z=None: TO_LL.transform(*(M @ np.array([x, y]) + t))
    feats = []
    for s in seeds:
        m = (lab == s["i"]).astype(np.uint8)
        cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        polys = []
        for k, c in enumerate(cs):
            if hier[0][k][3] != -1 or len(c) < 4:
                continue
            holes = [cs[j][:, 0, :] + 0.5 for j in range(len(cs)) if hier[0][j][3] == k and len(cs[j]) >= 4]
            p = Polygon(c[:, 0, :] + 0.5, holes).buffer(0)
            if p.area > 400:  # drop specks under ~0.015 km²
                polys.append(p)
        if not polys:
            continue
        g = unary_union(polys).simplify(1.5)
        g = stransform(lambda x, y: tuple(zip(*[to_ll(xx, yy) for xx, yy in zip(x, y)])), g)
        g = g.buffer(0.00003, join_style=2)  # ~3 m pad closes hairline slivers between independently simplified neighbours
        feats.append({"type": "Feature", "properties": {"key": s["name"], "bcgw_id": s["id"]}, "geometry": mapping(g)})
    # georeferencing check: distance from each projected road-atlas point to the nearest road stroke in the scan
    R = road_likelihood(np.asarray(Image.open(IMG).convert("RGB")))
    D = distance_transform_edt(R == 0)
    xy = (sample_points(10) - t) @ np.linalg.inv(M).T
    ok = (xy[:, 0] > 0) & (xy[:, 1] > 0) & (xy[:, 0] < R.shape[1] - 1) & (xy[:, 1] < R.shape[0] - 1)
    d = D[xy[ok, 1].astype(int), xy[ok, 0].astype(int)] * float(np.sqrt(abs(np.linalg.det(M))))
    print(f"road fit: median {np.median(d):.0f} m, 80th pct {np.percentile(d, 80):.0f} m (n={ok.sum()})")
    out = RAW / "38" / "richmond_traced.geojson"
    json.dump({"type": "FeatureCollection", "properties": {"source": "Richmond School District 2026-27 School Catchment Boundaries (PDF), traced",
               "road_fit_median_m": round(float(np.median(d)), 1)}, "features": feats}, open(out, "w"))
    print(len(feats), "catchments ->", out)


if __name__ == "__main__" and "--polygonize" in sys.argv:
    polygonize()
