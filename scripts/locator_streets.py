"""Which streets to look up in a district's School Locator, to pin down its catchment lines with the fewest searches.

The user runs each search (the locator has a visible reCAPTCHA) and saves the street's range page into
data/raw/<sd>/locator/; scripts/locator_fetch.py then opens the range links on those saved pages.

Method (greedy set cover): every internal elementary line in the current map is cut into ~200 m pieces. A street
"covers" a piece if it crosses that line within 150 m of the piece or runs along it (within 60 m). Streets are picked
one at a time, each time the one that covers the most pieces not yet covered (ties to the shorter street), until 90%
of pieces are covered or a street would add fewer than 2. Pieces already near an answered address (within 250 m) count
as covered, so a later round picks up where the answers left off.

Usage: python3 scripts/locator_streets.py 41 [43 ...]     ->  data/raw/<sd>/LOOKUP_STREETS.csv and a summary line
       python3 scripts/locator_streets.py --all              (every district with a public School Locator)"""
import csv, glob, json, re, sys
from collections import defaultdict
from pathlib import Path
from shapely.geometry import shape, box, Point
from shapely.ops import transform, unary_union
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
F = Transformer.from_crs(4326, 3005, always_xy=True).transform   # BC Albers, metres
PIECE, NEAR_X, ALONG, DONE_R, TARGET, MIN_GAIN = 200, 150, 60, 250, 0.90, 2
PUBLIC = [22, 33, 35, 37, 38, 40, 41, 42, 43, 46, 48, 57, 62, 63, 67, 68, 69, 70, 71, 72, 73, 74, 75, 79, 82, 83, 91]
SKIP = re.compile(r"^service road$|^unnamed|^lane$|Access|Private|private|Turning|Lane$|Ramp|Offramp|Onramp|Hwy|Highway|Freeway|Trail|Path", re.I)

_ROADS = None
def roads_index():
    global _ROADS
    if _ROADS is None:
        _ROADS = []
        for p in glob.glob(str(ROOT / "data/raw/basemap/*/roads.json")):
            fs = json.load(open(p))["features"]
            if fs:
                gs = [shape(f["geometry"]) for f in fs]
                _ROADS.append((unary_union([g.envelope for g in gs[::50]]).envelope.buffer(0.05), fs))
    return _ROADS


def plan(sd):
    import os   # MAP=<geojson>: rank against another map, e.g. locator_map.py output built from the answers so far
    path = Path(os.environ["MAP"]) if os.environ.get("MAP") else ROOT / f"dist/zealty-demo/d/e/{sd}.json"
    feats = json.load(open(path))["features"]
    cat = {}
    for f in feats:
        k = f["properties"].get("school") or f["properties"].get("key")
        cat[k] = transform(F, shape(f["geometry"]).buffer(0)).buffer(0)
    keys = list(cat)
    lines = []
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            L = cat[a].boundary.intersection(cat[b].buffer(5))
            if L.length > 100:
                lines.append(L)
    if not lines:
        return None
    # pieces of line
    pieces = []
    for L in lines:
        for g in getattr(L, "geoms", [L]):
            if g.geom_type != "LineString":
                continue
            n = max(1, int(g.length // PIECE))
            for i in range(n):
                pieces.append(g.interpolate((i + 0.5) * g.length / n))
    # answered addresses so far (if any)
    done_pts = []
    pts_file = ROOT / f"data/raw/{sd}/locator_points.json"
    if pts_file.exists():
        done_pts = [Point(*F(lon, lat)) for lon, lat, _ in json.load(open(pts_file))]
    done_streets = set()
    for page in glob.glob(str(ROOT / f"data/raw/{sd}/locator/*.html")):
        m = re.search(r"address ranges associated with <strong>([^<]+)</strong>", open(page, errors="replace").read())
        if m:
            done_streets.add(m.group(1).lower())
    covered = set(i for i, p in enumerate(pieces) if done_pts and min(p.distance(q) for q in done_pts) < DONE_R)
    # streets in the district
    dist_ll = unary_union([shape(f["geometry"]) for f in feats]).buffer(0)
    dist = unary_union(list(cat.values())).buffer(0)
    allL = unary_union(lines)
    streets = defaultdict(list)
    for env, fs in roads_index():
        if not env.intersects(dist_ll):
            continue
        for f in fs:
            nm = f["properties"].get("ROAD_NAME_FULL")
            if not nm or SKIP.search(nm) or f["properties"].get("ROAD_CLASS") in ("highway", "freeway", "ramp", "lane", "trail", "pedestrian"):
                continue
            g = shape(f["geometry"])
            if g.intersects(dist_ll):
                streets[nm].append(transform(F, g))
    cand = {}
    from shapely import STRtree
    tree = STRtree(pieces)
    for nm, gs in streets.items():
        if nm.lower() in done_streets:
            continue
        g = unary_union(gs).intersection(dist)
        if g.is_empty or g.distance(allL) > NEAR_X:
            continue
        cov = set()
        x = g.intersection(allL)  # crossings
        for c in getattr(x, "geoms", [x]) if not x.is_empty else []:
            cov |= set(int(i) for i in tree.query(c.buffer(NEAR_X)))
        along = g.intersection(allL.buffer(ALONG))
        if along.length > 40:
            cov |= set(int(i) for i in tree.query(along.buffer(ALONG)))
        if cov:
            cand[nm] = (cov, g.length)
    picks, total = [], len(pieces)
    while True:
        best = max(cand.items(), key=lambda kv: (len(kv[1][0] - covered), -kv[1][1]), default=None)
        if not best:
            break
        gain = len(best[1][0] - covered)
        if gain < MIN_GAIN or len(covered) >= TARGET * total:
            break
        covered |= best[1][0]
        picks.append((best[0], gain, round(best[1][1]), round(100 * len(covered) / total)))
        del cand[best[0]]
    return {"sd": sd, "schools": len(cat), "line_km": round(allL.length / 1000, 1), "pieces": total,
            "picks": picks, "coverage": round(100 * len(covered) / max(1, total))}


def main():
    sds = PUBLIC if "--all" in sys.argv else [int(a) for a in sys.argv[1:] if a.isdigit()]
    for sd in sds:
        r = plan(sd)
        if not r:
            print(sd, "no internal lines"); continue
        out = ROOT / f"data/raw/{sd}/LOOKUP_STREETS.csv"
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "w", newline="") as fh:
            w = csv.writer(fh); w.writerow(["order", "street", "new_line_pieces", "street_m", "coverage_after_pct"])
            for i, p in enumerate(r["picks"], 1):
                w.writerow([i, *p])
        print(f"SD{sd:>2}: {r['schools']:>3} schools, {r['line_km']:>6} km of lines -> {len(r['picks']):>3} streets "
              f"for {r['coverage']}% coverage; first: {', '.join(p[0] for p in r['picks'][:5])}", flush=True)


if __name__ == "__main__":
    main()
