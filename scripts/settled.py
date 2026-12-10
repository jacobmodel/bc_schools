"""Built-up land for Metro Vancouver: everything within ~250 m of a public street, with enclosed holes (parks,
lakes, golf courses inside the city) filled. Nearest-school areas are clipped to it so they stop at the mountains,
watersheds and farmland instead of running to the district edge.
In: data/raw/basemap/metro/roads.json  Out: data/build/settled_metro.geojson"""
import json, math
import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi
from shapely.geometry import shape, Polygon, mapping
from shapely.ops import unary_union
from common import RAW, BUILD

W, S, E, N = -123.33, 49.0, -122.40, 49.43  # metro default; other regions pass their tag
CELL_M, REACH_M = 50, 250
STREETS = {"local", "collector", "arterial", "highway", "freeway", "strata", "yield", "ramp", "lane", "alleyway"}


def main(tag="metro"):
    global W, S, E, N
    if tag != "metro":
        from common import load_yaml, ROOT
        W, S, E, N = next(r["bbox"] for r in load_yaml(ROOT / "registry" / "regions.yaml") if r["id"] == tag)
    ky = 110574; kx = 111320 * math.cos(math.radians((S + N) / 2))
    nx, ny = int((E - W) * kx / CELL_M), int((N - S) * ky / CELL_M)
    px = lambda x, y: ((x - W) / (E - W) * nx, (N - y) / (N - S) * ny)
    img = Image.new("L", (nx, ny), 0); d = ImageDraw.Draw(img)
    for f in json.load(open(RAW / "basemap" / tag / "roads.json"))["features"]:
        if f["properties"]["ROAD_CLASS"] in STREETS and f["geometry"]:
            d.line([px(x, y) for x, y in f["geometry"]["coordinates"]], fill=1, width=1)
    a = np.asarray(img).astype(bool)
    a = ndi.binary_dilation(a, iterations=REACH_M // CELL_M)
    a = ndi.binary_fill_holes(a)
    a = ndi.binary_opening(a, iterations=1)
    import cv2
    cs, hier = cv2.findContours(a.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    to_ll = lambda c: [(W + (u + 0.5) / nx * (E - W), N - (v + 0.5) / ny * (N - S)) for u, v in c[:, 0, :]]
    polys = [Polygon(to_ll(c)).buffer(0) for k, c in enumerate(cs) if hier[0][k][3] == -1 and len(c) >= 4 and cv2.contourArea(c) > 40]
    g = unary_union(polys).simplify(0.0003)
    if tag != "metro":  # big lakes ringed by roads get filled as "built-up": take them back out (> ~0.5 km²)
        lakes = [shape(f["geometry"]).buffer(0) for f in json.load(open(RAW / "basemap" / tag / "lakes.json"))["features"] if f["geometry"]]
        big = [l for l in lakes if l.area * kx * ky > 0.5e6]
        if big:
            g = g.difference(unary_union(big)).buffer(0)
    json.dump({"type": "Feature", "properties": {"reach_m": REACH_M}, "geometry": mapping(g)}, open(BUILD / f"settled_{tag}.geojson", "w"))
    print("settled area km²", round(g.area * kx * ky / 1e6), "polygons", len(getattr(g, "geoms", [g])))


if __name__ == "__main__":
    import sys
    main(*(sys.argv[1:2] or ["metro"]))
