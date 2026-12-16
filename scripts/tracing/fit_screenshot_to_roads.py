"""Place a district's screenshot-style catchment map (a web-map screenshot with one shaded catchment) and trace it.

The screenshot is in Web Mercator and north-up, so only its scale and position are unknown. The school the map is
for lies inside the shaded area, which bounds the search. For each candidate scale (metres of EPSG:3857 per image
pixel), BC Digital Road Atlas roads around the school are drawn at that scale and cross-correlated (FFT) with the
roads in the image (thin lines brighter than their surroundings); the scale whose best offset stands out most
(peak z-score) wins, then is refined. The catchment is the area inside the map's outline colour (the dominant
saturated colour), filled.

Usage: python3 scripts/tracing/fit_screenshot_to_roads.py roads1.json[,roads2.json...] image.png lon lat out.geojson [School name]
Prints scale, z-score and a road-overlap check; writes the traced polygon (lon/lat) with the fit in its properties."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import proj
import json, sys, colorsys, os
import numpy as np
from PIL import Image
from scipy import ndimage, signal
from shapely.geometry import shape, box, mapping
from shapely.ops import transform
from shapely import STRtree
from rasterio import features
from affine import Affine

T = proj(4326, 3857)
B = proj(3857, 4326)


def load_roads(paths):
    gs = []
    for p in paths:
        for f in json.load(open(p))["features"]:
            if f["properties"].get("ROAD_CLASS") in ("ferry", "trail", "pedestrian", "driveway", "water"):
                continue
            gs.append(transform(T, shape(f["geometry"]))); IS_MAJOR.append(f["properties"].get("ROAD_CLASS") in MAJOR)
    return gs, STRtree(gs)


IS_MAJOR = []


MAJOR = ("freeway", "highway", "arterial", "collector", "ramp")
LAKES = [p for p in os.environ.get("LAKES", "").split(",") if p]


def load_lakes():
    gs = [transform(T, shape(f["geometry"])).buffer(0) for p in LAKES for f in json.load(open(p))["features"]]
    return gs, (STRtree(gs) if gs else None)


def image_water(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    w = (b >= 222) & ((b - r) >= 40) & ((b - g) >= 15)
    return ndimage.binary_opening(w, iterations=1).astype(np.float32)


import os
ROADS, AREA = os.environ.get("ROADS", "bright"), os.environ.get("AREA", "outline")


def image_roads(rgb):
    g = rgb.mean(2)
    if ROADS == "dark":   # grey road lines on a white map (e.g. Sunshine Coast), skipping coloured hatching and black text
        bg = ndimage.maximum_filter(ndimage.median_filter(g, size=3), size=7)
        sat = rgb.max(2) - rgb.min(2)
        return (((bg - g) > 25) & (g > 95) & (g < 215) & (sat < 35)).astype(np.float32)
    bg = ndimage.median_filter(g, size=9)
    sat = rgb.max(2) - rgb.min(2)
    m = ((g - bg) > 7) & (g > 170) & (sat < 60)
    if os.environ.get("COLOURED_ROADS"):   # highways drawn in purple/pink and main roads in yellow (wide views)
        r, gg, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
        purple = (r > 170) & (b > 170) & (gg < r - 25) & (gg < b - 25)
        yellow = (r > 220) & (gg > 180) & (b < 160) & (r - b > 70)
        m = m | purple | yellow
    m = ndimage.binary_opening(m, structure=np.ones((1, 1)))
    return m.astype(np.float32)


def yellow_area(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    y = (r > 200) & (g > 190) & (b < 175)
    dens = ndimage.uniform_filter(y.astype(float), 9)
    m = ndimage.binary_closing(dens > 0.12, iterations=3)
    m = ndimage.binary_fill_holes(m)
    lab, n = ndimage.label(m)
    if n == 0:
        return None, None
    sizes = ndimage.sum(m, lab, range(1, n + 1))
    return np.isin(lab, [i + 1 for i, s_ in enumerate(sizes) if s_ > 0.03 * sizes.max()]), None


def redcell_area(rgb):
    """Cells enclosed by the red boundary lines that are mostly yellow-hatched (Sunshine Coast style)."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    red = (r > 170) & (g < 90) & (b < 90)
    red = ndimage.binary_dilation(red, iterations=2)
    y = (r > 200) & (g > 190) & (b < 175)
    lab, n = ndimage.label(~red)
    keep = np.zeros(red.shape, bool)
    for i in range(1, n + 1):
        cell = lab == i
        a = cell.sum()
        if a < 0.002 * cell.size:
            continue
        if y[cell].mean() > 0.10:
            keep |= cell
    keep = ndimage.binary_dilation(keep, iterations=3) & ~(ndimage.binary_dilation(keep, iterations=3) & False)
    return (ndimage.binary_fill_holes(keep) if keep.any() else None), None


def outline_area(rgb):
    if AREA == "yellow":
        return yellow_area(rgb)
    if AREA == "redcell":
        return redcell_area(rgb)
    hsv = np.array([colorsys.rgb_to_hsv(*(px / 255)) for px in rgb.reshape(-1, 3)]).reshape(rgb.shape)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    strong = (s > float(os.environ.get('OUTLINE_S', 0.55))) & (v > 0.45)
    hist = np.bincount((h[strong] * 72).astype(int), minlength=73)
    k = int(np.argmax(hist))
    hue = float(os.environ["OUTLINE_HUE"]) if os.environ.get("OUTLINE_HUE") else (k + 0.5) / 72
    d = np.minimum(np.abs(h - hue), 1 - np.abs(h - hue))
    border = strong & (d < 0.04)
    tint = (d < 0.05) & (s > 0.10) & (v > 0.55)          # the area's own semi-transparent fill
    region = ndimage.binary_closing(border | tint, iterations=3)
    filled = ndimage.binary_fill_holes(region)
    filled = ndimage.binary_opening(filled, iterations=3)
    lab, n = ndimage.label(filled)
    if n == 0:
        return None, hue
    sizes = ndimage.sum(filled, lab, range(1, n + 1))
    keep = np.isin(lab, [i + 1 for i, s_ in enumerate(sizes) if s_ > 0.02 * sizes.max()])
    return keep, hue


def fit(img_roads, roads, tree, cx, cy, scales, pad=1.0, img_water=None, lakes=None, ltree=None, all_out=None):
    H, W = img_roads.shape
    tmpl = img_roads - img_roads.mean()
    use_w = img_water is not None and ltree is not None and img_water.mean() > 0.01
    if use_w:
        tw = img_water - img_water.mean()
    best = None
    for s in scales:
        ww, hh = int(W * (1 + 2 * pad)), int(H * (1 + 2 * pad))
        x0, y1 = cx - ww * s / 2, cy + hh * s / 2
        win = box(x0, y1 - hh * s, x0 + ww * s, y1)
        idx = tree.query(win)
        if s > 18:  # wide views draw only the main roads
            idx = [i for i in idx if IS_MAJOR[i]] or idx
        sel = [roads[i] for i in idx]
        if not sel:
            continue
        tf = Affine(s, 0, x0, 0, -s, y1)
        R = features.rasterize([(g, 1) for g in sel], out_shape=(hh, ww), transform=tf, all_touched=True).astype(np.float32)
        R = ndimage.gaussian_filter(R, 1.0)
        C = signal.fftconvolve(R, tmpl[::-1, ::-1], mode="valid")   # C[r, c]: image top-left at (r, c) of the window
        C = (C - C.mean()) / (C.std() + 1e-9)
        if use_w:
            lk = [lakes[i] for i in ltree.query(win)]
            if lk:
                Wr = features.rasterize([(g, 1) for g in lk], out_shape=(hh, ww), transform=tf).astype(np.float32)
                Cw = signal.fftconvolve(Wr, tw[::-1, ::-1], mode="valid")
                if Cw.std() > 0:
                    C = C + 1.5 * (Cw - Cw.mean()) / Cw.std()
        z = (C.max() - C.mean()) / (C.std() + 1e-9)
        r, c = np.unravel_index(np.argmax(C), C.shape)
        cand = (z, s, x0 + c * s, y1 - r * s)                      # image top-left corner in 3857
        if all_out is not None:
            all_out.append(cand)
        if best is None or z > best[0]:
            best = cand
    return best


def main():
    road_paths, png, lon, lat, outp = sys.argv[1].split(","), sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), sys.argv[5]
    name = sys.argv[6] if len(sys.argv) > 6 else None
    roads, tree = load_roads(road_paths)
    rgb = np.asarray(Image.open(png).convert("RGB")).astype(float)
    H, W, _ = rgb.shape
    area, hue = outline_area(rgb)
    ir = image_roads(rgb)
    cx, cy = T(lon, lat)
    # the school is inside the shaded area: centre the search on it, at the area's centroid offset unknown -> pad
    lo, hi = (float(x) for x in os.environ.get('SCALES', '3,250').split(','))
    coarse = np.exp(np.linspace(np.log(lo), np.log(hi), 70))
    iw = image_water(rgb) if LAKES else None
    lakes, ltree = load_lakes()
    prev = os.environ.get("REUSE")                        # reuse a saved placement: only re-trace the area
    if prev:
        pp = json.load(open(prev))["features"][0]["properties"]
        z, s, X0, Y0 = pp["z"], pp["scale_m_per_px"], pp["x0"], pp["y0"]
    allc = [] if not prev else None
    if not prev:
      fit(ir, roads, tree, cx, cy, coarse, pad=1.0, img_water=iw, lakes=lakes, ltree=ltree, all_out=allc)
      # local maxima over scale, best five, each refined; keep the best refined fit
      zs = [c[0] for c in allc]
      peaks = [allc[i] for i in range(len(allc)) if (i == 0 or zs[i] >= zs[i - 1]) and (i == len(allc) - 1 or zs[i] >= zs[i + 1])]
      best = None
      for z0, s0, X0, Y0 in sorted(peaks, reverse=True)[:5]:
          fine = s0 * np.exp(np.linspace(-0.05, 0.05, 21))
          r = fit(ir, roads, tree, X0 + W * s0 / 2, Y0 - H * s0 / 2, fine, pad=0.15, img_water=iw, lakes=lakes, ltree=ltree)
          if r and (best is None or r[0] > best[0]):
              best = r
      z, s, X0, Y0 = best
    # check: share of image road pixels within 1.5 px of a real road at the fit
    win = box(X0, Y0 - H * s, X0 + W * s, Y0)
    R = features.rasterize([(g, 1) for g in (roads[i] for i in tree.query(win))], out_shape=(H, W), transform=Affine(s, 0, X0, 0, -s, Y0), all_touched=True)
    near = ndimage.binary_dilation(R > 0, iterations=2)
    hit = float((ir > 0)[near].sum() / max(1, (ir > 0).sum()))
    inside = None
    if area is not None:
        polys = [shape(g) for g, v in features.shapes(area.astype(np.uint8), mask=area) if v == 1]
        from shapely.ops import unary_union
        gpx = unary_union(polys).simplify(1.0)
        gll = transform(lambda x, y, z_=None: B(X0 + np.asarray(x) * s, Y0 - np.asarray(y) * s), gpx).buffer(0)
        from shapely.geometry import Point
        inside = gll.buffer(0.0005).contains(Point(lon, lat))
        json.dump({"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": mapping(gll), "properties": {
            "School": name, "scale_m_per_px": round(s, 3), "z": round(float(z), 1), "road_hit": round(hit, 3), "school_inside": bool(inside), "x0": X0, "y0": Y0, "w": W, "h": H}}]},
            open(outp, "w"))
    if len(sys.argv) > 7:  # overlay check image: real roads in red over the screenshot
        from PIL import ImageDraw
        im = Image.open(png).convert("RGB"); d = ImageDraw.Draw(im)
        for g in (roads[i] for i in tree.query(win)):
            for l in getattr(g, "geoms", [g]):
                d.line([((x - X0) / s, (Y0 - y) / s) for x, y in l.coords], fill=(220, 0, 0), width=1)
        im.save(sys.argv[7])
    print(f"{png.split('/')[-1]:<28} scale {s:7.2f} m/px  z {z:5.1f}  road-hit {hit:.2f}  school inside: {inside}")


if __name__ == "__main__":
    main()
