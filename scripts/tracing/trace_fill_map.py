"""Trace catchments from a district's colour-filled boundary map (one pale fill per catchment, bold outlines,
label discs), already placed on the ground with fit_map_to_roads.py.

Pale fill pixels are kept; everything drawn on top (roads, text, label discs, school buildings) is replaced by
the nearest pale pixel's colour. Bold saturated or dark outlines stay as walls. Each catchment then grows from
its label (a seed pixel) over the smoothed fill by watershed on colour change, so it stops where the fill
colour changes or at an outline. "out" seeds (water, land beyond the district) soak up everything else.

Usage: python3 scripts/tracing/trace_fill_map.py image.png fit.json seeds.json out.geojson [debug.png]
  seeds.json: [[u, v, "School name" | "out"], ...] in image pixels
  env: CROP=x0,y0,x1,y1  WALL_SAT=0.5 (outline saturation)  SMOOTH=5 (median filter px)
Writes one (multi)polygon per school in lon/lat, simplified to about a pixel."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import proj
import json, os, sys
import numpy as np
from PIL import Image
from scipy import ndimage
from skimage import color, filters, segmentation
from rasterio import features
from affine import Affine
from shapely.geometry import shape, mapping
from shapely.ops import unary_union, transform
from pyproj import Transformer

Image.MAX_IMAGE_PIXELS = None
B = proj(26910, 4326)


def main():
    png, fitp, seedp, outp = sys.argv[1:5]
    dbg = sys.argv[5] if len(sys.argv) > 5 else None
    rgb = np.asarray(Image.open(png).convert("RGB")).astype(float)
    H, W, _ = rgb.shape
    x0, y0, x1, y1 = (int(v) for v in os.environ.get("CROP", f"0,0,{W},{H}").split(","))
    mx, mn = rgb.max(2), rgb.min(2)
    sat = (mx - mn) / np.maximum(mx, 1)
    pale = (mx >= 195) & (sat < float(os.environ.get("PALE_SAT", 0.33)))
    pale = ndimage.binary_opening(pale, iterations=1)
    # walls: bold outlines (saturated or dark, at least ~3 px thick) but not the label discs, which get erased
    strong = (sat > float(os.environ.get("WALL_SAT", 0.5))) | (mx < 140)
    thick = ndimage.binary_opening(strong, iterations=1)
    # label discs: close the gaps the lettering leaves, then keep only shapes wider than any outline
    yy, xx = np.mgrid[-16:17, -16:17]
    discs = ndimage.binary_opening(ndimage.binary_closing(strong, iterations=4), structure=(xx ** 2 + yy ** 2) <= 256)
    discs = ndimage.binary_fill_holes(ndimage.binary_dilation(discs, iterations=5))
    disc_lab, _ = ndimage.label(discs)
    walls = thick & ~discs
    if os.environ.get("RED_LINES"):         # thin red boundary lines on a white map: every red pixel is a wall
        red = (rgb[..., 0] > 170) & (rgb[..., 1] < 110) & (rgb[..., 2] < 110)
        walls |= ndimage.binary_dilation(red, iterations=int(os.environ["RED_LINES"]))
    if os.environ.get("GREY_WALLS"):        # light-grey boundary lines, thicker than the (darker) road lines
        lo, hi, it = (int(x) for x in os.environ["GREY_WALLS"].split(","))
        gw = (sat < 0.08) & (mx >= lo) & (mx <= hi)
        walls |= ndimage.binary_opening(gw, iterations=it) & ~discs
    # erase everything drawn on the fills: take each non-pale pixel's colour from the nearest pale pixel
    idx = ndimage.distance_transform_edt(~pale, return_distances=False, return_indices=True)
    fill = rgb[idx[0], idx[1]]
    k = int(os.environ.get("SMOOTH", 5))
    fill = np.stack([ndimage.median_filter(fill[..., c], size=k) for c in range(3)], -1)
    lab = color.rgb2lab(fill / 255.0)
    grad = np.max([filters.sobel(lab[..., c]) for c in range(3)], axis=0)
    grad[walls] = grad.max() * 2 + 50
    outside = np.ones((H, W), bool); outside[y0:y1, x0:x1] = False
    seeds = json.load(open(seedp))
    names = []
    markers = np.zeros((H, W), np.int32)
    for u, v, name in seeds:
        if name not in names:
            names.append(name)
        i = names.index(name) + 1
        markers[max(0, v - 3):v + 4, max(0, u - 3):u + 4] = i
        if disc_lab[v, u]:                  # a seed on a label disc grows from the whole disc
            markers[disc_lab == disc_lab[v, u]] = i
    out_id = names.index("out") + 1 if "out" in names else len(names) + 1
    if "out" not in names:
        names.append("out")
    markers[outside] = out_id
    seg = segmentation.watershed(grad, markers)
    seg[walls] = 0                          # wall pixels go to the nearer side
    near = ndimage.distance_transform_edt(seg == 0, return_distances=False, return_indices=True)
    seg = seg[near[0], near[1]]
    fitd = json.load(open(fitp)); fit = fitd["px_to_utm"]
    B = Transformer.from_crs(int(fitd.get("crs", "EPSG:26910").split(":")[1]), 4326, always_xy=True).transform
    tf = Affine(fit[0], fit[1], fit[2], fit[3], fit[4], fit[5])
    feats = []
    for i, name in enumerate(names, 1):
        if name == "out":
            continue
        polys = [shape(g) for g, val in features.shapes(seg.astype(np.int32), mask=seg == i, transform=tf) if val == i]
        if not polys:
            print("no area for", name, file=sys.stderr); continue
        g = unary_union(polys).buffer(0).simplify(abs(fit[0]) * 1.0)
        km2 = g.area / 1e6
        g = transform(B, g)
        feats.append({"type": "Feature", "properties": {"school": name, "km2": round(km2, 3)}, "geometry": mapping(g)})
        print(f"{name:40s} {km2:8.2f} km2", file=sys.stderr)
    json.dump({"type": "FeatureCollection", "features": feats}, open(outp, "w"))
    if dbg:
        rng = np.random.default_rng(3)
        pal = rng.integers(40, 255, (len(names) + 2, 3)); pal[out_id] = (255, 255, 255)
        over = (0.45 * rgb + 0.55 * pal[seg]).astype(np.uint8)
        b = segmentation.find_boundaries(seg)
        over[b] = (0, 0, 0)
        Image.fromarray(over).save(dbg)


if __name__ == "__main__":
    main()
