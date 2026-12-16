"""Catchment lines from a vector district map PDF (e.g. Sooke SD62's 2020 schools map), georeferenced by fitting the
map's drawn district outline to the official district boundary (UTM, north-up: scale + offset, then refined).
Usage: python3 trace_vector_pdf.py <sd> <pdf> <outdir> 'level:R,G,B:width' ...   (stroke colour/width per level)"""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
import json, sys
import numpy as np
import pymupdf
from pyproj import Transformer
from scipy.optimize import minimize
from scipy.spatial import cKDTree
from shapely.geometry import LineString, mapping
from province import district_geom

import os
CRS = int(os.environ.get("TRACE_CRS", "26910"))
T = Transformer.from_crs(4326, CRS, always_xy=True)
TI = Transformer.from_crs(CRS, 4326, always_xy=True)


def paths(page, col, width, tol=0.03):
    out = []
    for dr in page.get_drawings():
        c, w = dr.get("color"), dr.get("width") or 0
        if not c or dr["type"] != "s" or max(abs(a - b) for a, b in zip(c, col)) > tol or abs(w - width) > 0.15:
            continue
        pts = []
        for it in dr["items"]:
            if it[0] == "l":
                a, b = it[1], it[2]
                if pts and (abs(pts[-1][0] - a.x) > 0.01 or abs(pts[-1][1] - a.y) > 0.01):
                    out.append(pts); pts = []
                if not pts:
                    pts.append((a.x, a.y))
                pts.append((b.x, b.y))
            elif it[0] == "c":
                a, d = it[1], it[4]
                if not pts:
                    pts.append((a.x, a.y))
                pts.append((d.x, d.y))
        if len(pts) > 1:
            out.append(pts)
    return out


def main(sd, pdf, outdir, *specs):
    page = pymupdf.open(pdf)[0]
    levels = {}
    for sp in specs:
        lv, rgb, w = sp.split(":")
        levels[lv] = paths(page, tuple(float(x) for x in rgb.split(",")), float(w))
        print(lv, len(levels[lv]), "paths")
    # georeference: the outermost level (secondary) traces the district edge
    from shapely.geometry import shape
    from common import BUILD
    land = shape(json.load(open(BUILD / "bc_land.json"))["geometry"]).buffer(0)
    dg = district_geom(int(sd)).intersection(land)  # the map's outline follows the coast; the legal boundary runs out to sea
    ring = np.array([T.transform(x, y) for poly in getattr(dg, "geoms", [dg]) for x, y in poly.exterior.coords])
    plen = lambda pl: sum(np.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pl, pl[1:]))
    for lv in levels:  # legend swatches are short stand-alone strokes: drop them
        levels[lv] = [pl for pl in levels[lv] if plen(pl) > 40]
    outline = np.array([p for pl in levels["secondary"] for p in pl])
    print("outline bbox (pt):", outline.min(0).round(), outline.max(0).round())
    # initial: match bounding boxes (PDF y grows downward)
    (px0, py0), (px1, py1) = outline.min(0), outline.max(0)
    (ux0, uy0), (ux1, uy1) = ring.min(0), ring.max(0)
    s0 = ((ux1 - ux0) / (px1 - px0) + (uy1 - uy0) / (py1 - py0)) / 2
    x0 = [s0, ux0 - px0 * s0, uy1 + py0 * s0, 0.0]
    tree = cKDTree(ring)
    sample = outline[:: max(1, len(outline) // 4000)]

    def f(v):
        s, tx, ty, th = v
        c, sn = np.cos(th), np.sin(th)
        X = s * (c * sample[:, 0] + sn * sample[:, 1]) + tx
        Y = -s * (-sn * sample[:, 0] + c * sample[:, 1]) + ty
        d, _ = tree.query(np.c_[X, Y])
        return np.median(np.minimum(d, 2000))
    r = minimize(f, x0, method="Nelder-Mead", options={"xatol": 0.01, "fatol": 0.1, "maxiter": 4000})
    # refine on streets: the map's thin grey road lines against the Digital Road Atlas (where a basemap region covers it)
    roads_pdf = np.array([q for pl in paths(page, (0.57, 0.57, 0.57), 0.1) for q in pl])
    import glob
    from shapely.geometry import shape as _shape
    dra = []
    for fp in glob.glob(str(BUILD.parent / "raw" / "basemap" / "*" / "roads.json")):
        for ft in json.load(open(fp))["features"]:
            if ft["geometry"] and ft["properties"].get("ROAD_CLASS") in ("arterial", "collector", "local", "highway", "freeway"):
                ls = _shape(ft["geometry"])
                for k in range(0, int(ls.length / 0.0003) + 1):
                    q = ls.interpolate(min(k * 0.0003, ls.length)); dra.append(T.transform(q.x, q.y))
    if len(roads_pdf) and dra:
        rtree = cKDTree(np.array(dra))
        rs = roads_pdf[:: max(1, len(roads_pdf) // 15000)]
        def g(v):
            s_, tx_, ty_, th_ = v
            c_, sn_ = np.cos(th_), np.sin(th_)
            X = s_ * (c_ * rs[:, 0] + sn_ * rs[:, 1]) + tx_
            Y = -s_ * (-sn_ * rs[:, 0] + c_ * rs[:, 1]) + ty_
            d, _ = rtree.query(np.c_[X, Y])
            d = d[d < 600]  # only map roads that have an atlas road nearby
            return np.median(d) if len(d) > 500 else 1e9
        best = r.x
        for rad in (600, 250, 100):  # shrinking search: coarse to fine
            r2 = minimize(g, best, method="Nelder-Mead", options={"xatol": 0.001, "fatol": 0.05, "maxiter": 6000})
            best = r2.x
        print(f"street refine: median road offset {g(best):.1f} m")
        r.x = best
    gfile = os.environ.get("TRACE_GEOREF")  # a better fit from school markers, if one was made
    if gfile:
        gg = json.load(open(gfile)); r.x = [gg["scale"], gg["tx"], gg["ty"], gg["theta"]]; r.fun = f(r.x)
        print("using georef from school markers:", gfile)
    s, tx, ty, th = r.x
    print(f"fit: scale {s:.2f} m/pt, rotation {np.degrees(th):.3f}°, median outline offset {r.fun:.0f} m (start {f(x0):.0f} m)")
    c, sn = np.cos(th), np.sin(th)
    to_ll = lambda x, y: TI.transform(s * (c * x + sn * y) + tx, -s * (-sn * x + c * y) + ty)
    for lv, pls in levels.items():
        feats = [{"type": "Feature", "properties": {"TYPE": "B"}, "geometry": mapping(LineString([to_ll(x, y) for x, y in pl]))} for pl in pls]
        json.dump({"type": "FeatureCollection", "features": feats}, open(f"{outdir}/{lv}_lines.geojson", "w"))
    json.dump({"scale": s, "tx": tx, "ty": ty, "theta": th, "median_offset_m": r.fun}, open(f"{outdir}/georef.json", "w"))


if __name__ == "__main__":
    main(*sys.argv[1:])
