"""Place a district's own catchment map image (a GIS export: north-up, one projection, no tiles) on the ground.

The map's road lines are matched against BC Digital Road Atlas roads by FFT cross-correlation, scanning scale
(metres per image pixel) and a small rotation; the best (scale, rotation, offset) gives a similarity transform
from image pixels to UTM zone 10 (EPSG:26910). Used for maps that are too large for screenshot fitting and come
with no georeferencing (e.g. SD42's PDF maps).

Usage: python3 scripts/tracing/fit_map_to_roads.py image.png roads.json lon lat out_fit.json
  lon, lat: a point near the middle of the mapped area (search window centre)
  env: SCALES=lo,hi (m/px, default 4,12)  ANGLES=-1.5,1.5,0.5 (deg)  CROP=x0,y0,x1,y1 (map area, px)
       GREY=lo,hi (road grey level, default 95,175)  WIN=metres (search half-size, default 30000)
Writes {"px_to_utm": [a, b, c, d, e, f]} with x = a*u + b*v + c, y = d*u + e*v + f, plus the fit's scores."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import proj
import json, os, sys
import numpy as np
from PIL import Image
from scipy import ndimage, signal
from shapely.geometry import shape
from shapely.ops import transform
from rasterio import features
from affine import Affine

Image.MAX_IMAGE_PIXELS = None
T = proj(4326, 26910)
SKIP = ("ferry", "trail", "pedestrian", "driveway", "water", "proposed", "restricted", "recreation", "resource")


def image_roads(rgb):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    if os.environ.get("ROADS") == "dark":       # roads under a tinted fill: thin lines darker than their surroundings
        lum = rgb.mean(2)
        bg = ndimage.median_filter(lum, size=9)
        thin = (bg - lum) > float(os.environ.get("DARK_DELTA", 30))
        sat = (rgb.max(2) - rgb.min(2)) / np.maximum(rgb.max(2), 1)
        thin &= sat < 0.45                       # not the coloured boundary lines or labels
        blobs = ndimage.binary_opening(thin, iterations=3)
        return (thin & ~ndimage.binary_dilation(blobs, iterations=2)).astype(np.float32)
    lo, hi = (int(x) for x in os.environ.get("GREY", "95,175").split(","))
    grey = (abs(r - g) < 14) & (abs(g - b) < 14) & (r >= lo) & (r <= hi)
    blobs = ndimage.binary_opening(grey, iterations=3)          # thick grey things (label discs, buildings) are not roads
    return (grey & ~ndimage.binary_dilation(blobs, iterations=2)).astype(np.float32)


def main():
    png, roadp, lon, lat, outp = sys.argv[1], sys.argv[2], float(sys.argv[3]), float(sys.argv[4]), sys.argv[5]
    rgb = np.asarray(Image.open(png).convert("RGB")).astype(int)
    H, W, _ = rgb.shape
    crop = [int(x) for x in os.environ.get("CROP", f"0,0,{W},{H}").split(",")]
    m = image_roads(rgb)
    keep = np.zeros_like(m); keep[crop[1]:crop[3], crop[0]:crop[2]] = 1
    m *= keep
    print("image road pixels", int(m.sum()), file=sys.stderr)

    cx, cy = T(lon, lat)
    R = float(os.environ.get("WIN", 30000))
    roads = [transform(T, shape(f["geometry"])) for f in json.load(open(roadp))["features"]
             if f["properties"].get("ROAD_CLASS") not in SKIP]
    lo, hi = (float(x) for x in os.environ.get("SCALES", "4,12").split(","))
    a0, a1, da = (float(x) for x in os.environ.get("ANGLES", "-1.5,1.5,0.5").split(","))

    def ref_grid(cell):
        n = int(2 * R / cell)
        tf = Affine(cell, 0, cx - R, 0, -cell, cy + R)
        g = features.rasterize([(r, 1) for r in roads], out_shape=(n, n), transform=tf, all_touched=True)
        return ndimage.binary_dilation(g, iterations=1).astype(np.float32), tf

    def score(s, ang, cell, ref):
        # image -> ground grid at `cell` metres: zoom by s/cell, rotate by ang (map north vs grid north)
        z = s / cell
        img = ndimage.zoom(m, z, order=1) > 0.2
        img = ndimage.rotate(img.astype(np.float32), ang, reshape=True, order=0)
        img = ndimage.binary_dilation(img, iterations=1).astype(np.float32)
        img -= img.mean()
        c = signal.fftconvolve(ref - ref.mean(), img[::-1, ::-1], mode="valid")
        k = np.unravel_index(np.argmax(c), c.shape)
        z_score = (c[k] - c.mean()) / (c.std() + 1e-9)
        return z_score, k, img.shape

    best = None
    cell = float(os.environ.get("COARSE_CELL", 40))
    ref, tf = ref_grid(cell)
    for s in np.arange(lo, hi, (hi - lo) / 24):
        for ang in np.arange(a0, a1 + 1e-9, da):
            zs, k, shp = score(s, ang, cell, ref)
            if best is None or zs > best[0]:
                best = (zs, s, ang)
    print("coarse", best, file=sys.stderr)
    cell = float(os.environ.get("FINE_CELL", 15))
    ref, tf = ref_grid(cell)
    fine = None
    for s in np.linspace(best[1] * 0.97, best[1] * 1.03, 13):
        for ang in np.arange(best[2] - 0.5, best[2] + 0.51, 0.125):
            zs, k, shp = score(s, ang, cell, ref)
            if fine is None or zs > fine[0]:
                fine = (zs, s, ang, k, shp)
    zs, s, ang, (row, col), shp = fine
    print(f"fit: {s:.3f} m/px, rotation {ang:+.3f} deg, z {zs:.1f}", file=sys.stderr)
    # Build the pixel -> UTM transform. ndimage.rotate rotates counter-clockwise by `ang` about the array centre and
    # pads to `shp`; the rotated image's top-left sits at ground grid cell (row, col).
    th = np.deg2rad(ang)
    ch, cw = (H * s / cell) / 2, (W * s / cell) / 2                  # zoomed image centre (rows, cols)
    rh, rw = shp[0] / 2, shp[1] / 2                                   # rotated image centre
    # zoomed pixel (u', v') = (u, v) * s/cell ; rotate about centre: in (col, row) with row down,
    # ndimage.rotate by +ang turns the picture counter-clockwise as displayed.
    k = s / cell
    ct, st = np.cos(th), np.sin(th)
    # col_r = ct*(col_z - cw) + st*(row_z - ch) + rw ; row_r = -st*(col_z - cw) + ct*(row_z - ch) + rh
    a = np.array([[ct * k, st * k], [-st * k, ct * k]])
    off = np.array([-ct * cw - st * ch + rw, st * cw - ct * ch + rh])
    # ground: x = x0 + cell*(col + col_r), y = y0 - cell*(row + row_r)
    x0, y0 = tf.c, tf.f
    A = [cell * a[0, 0], cell * a[0, 1], x0 + cell * (col + off[0]),
         -cell * a[1, 0], -cell * a[1, 1], y0 - cell * (row + off[1])]
    A = [float(v) for v in A]
    json.dump({"px_to_utm": A, "crs": "EPSG:26910", "m_per_px": float(s), "rotation_deg": float(ang), "z": float(zs),
               "image": os.path.basename(png), "size": [W, H]}, open(outp, "w"), indent=1)
    print(outp, file=sys.stderr)
    if os.environ.get("CHECK"):                     # real roads drawn in red over the image, to judge the fit
        M = np.array([[A[0], A[1], A[2]], [A[3], A[4], A[5]], [0, 0, 1]])
        inv = np.linalg.inv(M)
        im = Image.fromarray(rgb.astype(np.uint8)); px = im.load()
        for r in roads:
            for ln in getattr(r, "geoms", [r]):
                xy = np.asarray(ln.coords)
                for i in range(len(xy) - 1):
                    for t in np.linspace(0, 1, 8):
                        x, y = xy[i] * (1 - t) + xy[i + 1] * t
                        u, v, _ = inv @ [x, y, 1]
                        if 0 <= u < W and 0 <= v < H:
                            px[int(u), int(v)] = (255, 0, 0)
        im.save(os.environ["CHECK"])


if __name__ == "__main__":
    main()
