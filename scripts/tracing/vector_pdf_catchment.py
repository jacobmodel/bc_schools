"""Catchment boundary from a vector PDF map (e.g. Burnaby School District's CorelDRAW maps on the City of Burnaby base
map): the catchment is the thickest stroke on the page; the map is placed on the ground from its own street labels and
street lines, with no georeferencing in the file.

1. Street-name labels (text lines like "10TH AV", "LOUGHEED HY") are matched to BC Digital Road Atlas roads of the same
   name. A similarity transform (PDF -> UTM 10) is found by RANSAC over label pairs, scored by how close every label
   lands to its own named road.
2. It is refined (affine, robust least squares) on label-to-named-road distances plus the PDF's grey street lines'
   distances to the nearest road.
3. The thick boundary stroke becomes a polygon, transformed to lon/lat.

Usage: python3 scripts/tracing/vector_pdf_catchment.py roads.json out.geojson map1.pdf [map2.pdf ...]
  env: BBOX=w,s,e,n (lon/lat window for candidate roads)  MIN_WIDTH=3.5 (boundary stroke width, pt)  RED=1 (only red strokes: maps with a dark frame)  ALL=1 (keep every area)
Each feature: file, fit stats (labels matched, median label/road distances) and the boundary in lon/lat."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import proj
import json, os, re, sys, random
import numpy as np
import pymupdf
from shapely.geometry import shape, Point, LineString, Polygon, mapping
from shapely.ops import unary_union, polygonize, transform
from shapely import STRtree
from scipy import optimize

T = proj(4326, 26910)
B = proj(26910, 4326)
SUF = {"AV": "AVE", "AVE": "AVE", "AVENUE": "AVE", "ST": "ST", "STREET": "ST", "RD": "RD", "ROAD": "RD", "DR": "DR", "DRIVE": "DR",
       "HY": "HWY", "HWY": "HWY", "HIGHWAY": "HWY", "PL": "PL", "PLACE": "PL", "CR": "CRES", "CRES": "CRES", "CRESCENT": "CRES",
       "CT": "CT", "CRT": "CT", "COURT": "CT", "WY": "WAY", "WAY": "WAY", "BLVD": "BLVD", "BV": "BLVD", "PY": "PKWY", "PKY": "PKWY",
       "PKWY": "PKWY", "PARKWAY": "PKWY", "LN": "LANE", "LANE": "LANE", "GT": "GATE", "GATE": "GATE", "TER": "TERR", "TERR": "TERR", "SQ": "SQ"}


def norm(s):
    w = re.sub(r"[^A-Z0-9 ]", " ", s.upper()).split()
    if not w:
        return ""
    if w[-1] in SUF:
        w[-1] = SUF[w[-1]]
    return " ".join(w)


def load_roads(path, bbox):
    w, s, e, n = bbox
    by, allr = {}, []
    for f in json.load(open(path))["features"]:
        g = shape(f["geometry"])
        if not g.intersects(Polygon([(w, s), (e, s), (e, n), (w, n)])):
            continue
        gu = transform(T, g)
        allr.append(gu)
        nm = norm(f["properties"].get("ROAD_NAME_FULL") or "")
        if nm:
            by.setdefault(nm, []).append(gu)
    return {k: unary_union(v) for k, v in by.items()}, allr


def fit_one(pdf, roads_by, roads_all, rtree, min_width):
    doc = pymupdf.open(pdf); page = doc[0]
    # labels: one entry per text line
    labs = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            txt = " ".join(sp["text"] for sp in ln["spans"]).strip()
            nm = norm(txt)
            if nm in roads_by and len(nm) > 3:
                x0, y0, x1, y1 = ln["bbox"]
                labs.append(((x0 + x1) / 2, -(y0 + y1) / 2, nm))
    dr = page.get_drawings()
    W, H = page.rect.width, page.rect.height
    thick = [d for d in dr if d.get("color") and (d.get("width") or 0) >= min_width and d["type"] in ("s", "fs")
             and not (d["rect"].width > 0.95 * W and d["rect"].height > 0.95 * H)
             and (not os.environ.get("RED") or (d["color"][0] > 0.7 and d["color"][1] < 0.3))]
    greys = [d for d in dr if d.get("color") and d["type"] == "s" and abs(d["color"][0] - 0.45) < 0.06 and abs(d["color"][0] - d["color"][2]) < 0.05]
    gpts = []
    for d in greys:
        for it in d["items"]:
            if it[0] == "l":
                for t in (0.0, 0.5, 1.0):
                    gpts.append((it[1].x * (1 - t) + it[2].x * t, -(it[1].y * (1 - t) + it[2].y * t)))
    gpts = np.array(gpts[::3]) if gpts else np.zeros((0, 2))
    if len(labs) < 4:
        return None, f"only {len(labs)} labels matched"
    L = np.array([(x, y) for x, y, _ in labs]); names = [n for _, _, n in labs]
    cent = np.array([(roads_by[n].centroid.x, roads_by[n].centroid.y) for n in names])

    def apply(M, P):
        return np.c_[M[0] * P[:, 0] + M[1] * P[:, 1] + M[2], M[3] * P[:, 0] + M[4] * P[:, 1] + M[5]]

    def label_d(M):
        Q = apply(M, L)
        return np.array([roads_by[n].distance(Point(q)) for q, n in zip(Q, names)])

    def sim_from(i, j):
        p, q = L[i], L[j]; P, Q = cent[i], cent[j]
        dp, dQ = q - p, Q - P
        if np.hypot(*dp) < 30: return None
        s = np.hypot(*dQ) / np.hypot(*dp); a = np.arctan2(dQ[1], dQ[0]) - np.arctan2(dp[1], dp[0])
        c, sn = s * np.cos(a), s * np.sin(a)
        M = np.array([c, -sn, 0, sn, c, 0.0]); M[2] = P[0] - (c * p[0] - sn * p[1]); M[5] = P[1] - (sn * p[0] + c * p[1])
        return M
    rng = random.Random(1); best = None
    idx = list(range(len(L)))
    for _ in range(min(600, len(L) * len(L))):
        i, j = rng.sample(idx, 2)
        M = sim_from(i, j)
        if M is None: continue
        sc = np.hypot(M[0], M[3])
        if not (0.5 < sc < 50): continue
        d = label_d(M); score = np.median(np.minimum(d, 500))
        if best is None or score < best[0]: best = (score, M)
    M0 = best[1]
    d0 = label_d(M0)
    keep = d0 < max(60, np.percentile(d0, 70))

    def resid(m):
        r = list(np.minimum(label_d(m)[keep], 300) * 2.0)
        if len(gpts):
            Q = apply(m, gpts)
            r += [min(roads_all[k].distance(Point(q)) for k in rtree.query(Point(q).buffer(80))) if len(rtree.query(Point(q).buffer(80))) else 80 for q in Q]
        return np.array(r)
    sol = optimize.least_squares(resid, M0, loss="soft_l1", f_scale=10, max_nfev=300, x_scale=np.abs(M0) + 1e-3)
    M = sol.x
    dl = label_d(M)
    # boundary polygon from the thick stroke(s)
    lines = []
    for d in thick:
        for it in d["items"]:
            if it[0] == "l": lines.append(LineString([(it[1].x, -it[1].y), (it[2].x, -it[2].y)]))
            elif it[0] == "c": lines.append(LineString([(it[1].x, -it[1].y), (it[4].x, -it[4].y)]))
            elif it[0] == "re":
                r = it[1]; lines.append(LineString([(r.x0, -r.y0), (r.x1, -r.y0), (r.x1, -r.y1), (r.x0, -r.y1), (r.x0, -r.y0)]))
    merged = unary_union(lines)
    polys = list(polygonize(merged))
    if not polys:   # an open path: close it
        coords = [c for l in lines for c in l.coords]
        polys = [Polygon(coords).buffer(0)]
    poly = max(polys, key=lambda p: p.area)
    if os.environ.get("ALL"):   # a map with several areas: keep every face at least 5% the size of the largest
        from shapely.geometry import MultiPolygon
        poly = MultiPolygon([q for q in polys if q.area > 0.05 * poly.area])
    gu = transform(lambda x, y, z=None: tuple(apply(M, np.c_[np.atleast_1d(x), np.atleast_1d(y)]).T), poly)
    stats = {"labels": int(len(L)), "labels_used": int(keep.sum()), "median_label_m": round(float(np.median(dl)), 1),
             "median_street_m": round(float(np.median(resid(M)[int(keep.sum()):])) if len(gpts) else -1, 1),
             "m_per_pt": round(float(np.hypot(M[0], M[3])), 3), "area_km2": round(gu.area / 1e6, 3)}
    return transform(B, gu), stats


def main():
    roadp, outp, pdfs = sys.argv[1], sys.argv[2], sys.argv[3:]
    bbox = [float(v) for v in os.environ.get("BBOX", "-123.03,49.18,-122.88,49.30").split(",")]
    roads_by, roads_all = load_roads(roadp, bbox)
    rtree = STRtree(roads_all)
    feats = []
    for p in pdfs:
        g, st = fit_one(p, roads_by, roads_all, rtree, float(os.environ.get("MIN_WIDTH", 3.5)))
        print(os.path.basename(p), st, file=sys.stderr)
        if g is not None:
            feats.append({"type": "Feature", "properties": {"file": os.path.basename(p), **st}, "geometry": mapping(g)})
    json.dump({"type": "FeatureCollection", "features": feats}, open(outp, "w"))


if __name__ == "__main__":
    main()
