"""Read filled vector polygons from a georeferenced PDF (an ArcGIS GeoPDF export with a /VP Viewport whose /Measure
has /GPTS lat/lon tie points for the viewport /BBox), e.g. a school district's catchment map.

Each filled path inside the map frame becomes a polygon in lon/lat (PDF -> viewport unit square -> UTM by an
affine fit to the four tie points -> lon/lat). Polygons are named later by the schools inside them.

Usage: python3 scripts/tracing/geopdf_polygons.py map.pdf out.geojson [min_area_m2]
Writes every filled polygon with its fill colour (hex) and area; print a summary by colour."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import proj
import json, re, sys
import numpy as np
import pymupdf
from shapely.geometry import Polygon, mapping
from shapely.ops import unary_union

pdf, outp = sys.argv[1], sys.argv[2]
min_area = float(sys.argv[3]) if len(sys.argv) > 3 else 2000
doc = pymupdf.open(pdf); page = doc[0]
src = doc.xref_object(page.xref)
bbox = [float(v) for v in re.search(r"/BBox\s*\[([^\]]+)\]", src.split("/VP", 1)[1]).group(1).split()]
g = [float(v) for v in re.search(r"/GPTS\s*\[([^\]]+)\]", src).group(1).split()]
l = [float(v) for v in re.search(r"/LPTS\s*\[([^\]]+)\]", src).group(1).split()]
zone = int(re.search(r"Zone (\d+)", src).group(1)) if re.search(r"Zone (\d+)", src) else 10
T = proj(4326, 26900 + zone)
B = proj(26900 + zone, 4326)
U = np.array([T(g[i + 1], g[i]) for i in range(0, len(g), 2)])           # GPTS are lat, lon pairs
L = np.array([[l[i], l[i + 1]] for i in range(0, len(l), 2)])
A = np.c_[L, np.ones(len(L))]
cx, cy = np.linalg.lstsq(A, U[:, 0], rcond=None)[0], np.linalg.lstsq(A, U[:, 1], rcond=None)[0]
res = np.hypot(A @ cx - U[:, 0], A @ cy - U[:, 1]).max()
H = page.rect.height
def to_utm(x, y):                       # PyMuPDF (top-left origin) -> PDF user space -> viewport unit square -> UTM
    px, py = x, H - y
    lx, ly = (px - bbox[0]) / (bbox[2] - bbox[0]), (py - bbox[1]) / (bbox[3] - bbox[1])
    return (cx[0] * lx + cx[1] * ly + cx[2], cy[0] * lx + cy[1] * ly + cy[2])
print(f"tie-point fit residual {res:.2f} m, UTM zone {zone}", file=sys.stderr)
feats = []
for d in page.get_drawings():
    if d.get("fill") is None:
        continue
    rings, cur = [], []
    for it in d["items"]:
        if it[0] == "l":
            if not cur: cur.append(it[1])
            cur.append(it[2])
        elif it[0] == "c":
            if not cur: cur.append(it[1])
            cur.append(it[4])
        elif it[0] == "re":
            r = it[1]; rings.append([r.tl, r.tr, r.br, r.bl]); continue
        elif it[0] == "qu":
            q = it[1]; rings.append([q.ul, q.ur, q.lr, q.ll]); continue
        if cur and len(cur) > 2 and (abs(cur[0].x - cur[-1].x) + abs(cur[0].y - cur[-1].y)) < 0.01:
            rings.append(cur); cur = []
    if len(cur) > 2:
        rings.append(cur)
    polys = []
    for r in rings:
        p = Polygon([to_utm(pt.x, pt.y) for pt in r]).buffer(0)
        if not p.is_empty: polys.append(p)
    if not polys:
        continue
    # even-odd: holes are later rings inside earlier ones
    geom = polys[0]
    for p in polys[1:]:
        geom = geom.symmetric_difference(p)
    geom = geom.buffer(0)
    if geom.area < min_area:
        continue
    col = "#%02x%02x%02x" % tuple(int(round(c * 255)) for c in d["fill"])
    ll = Polygon() if geom.is_empty else geom
    from shapely.ops import transform
    feats.append({"type": "Feature", "properties": {"fill": col, "area_m2": round(geom.area), "seqno": d.get("seqno")},
                  "geometry": mapping(transform(B, ll))})
json.dump({"type": "FeatureCollection", "features": feats}, open(outp, "w"))
from collections import Counter
c = Counter(f["properties"]["fill"] for f in feats)
print(len(feats), "filled polygons;", len(c), "colours; largest:", sorted(((f["properties"]["area_m2"] // 10000) / 100, f["properties"]["fill"]) for f in feats)[-8:], file=sys.stderr)
