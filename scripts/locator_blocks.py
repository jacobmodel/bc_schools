"""Catchments from School Locator answers as a search over city blocks: boundaries follow streets.

Units: the district's land cut by its streets and lanes (Digital Road Atlas), so every unit is a block or half-block and
every line between two units is a street or a lane. Known: each answered address (data/raw/<sd>/locator_points.json, from
locator_map.py) lies in a unit, which takes its school (majority if answers disagree); each school's site, likewise.
Search: every other unit takes the school it reaches most cheaply across the unit graph (multi-source Dijkstra). Crossing
a street costs by its class, so the meeting lines between schools settle on arterials and collectors, where districts
draw them, rather than mid-block. Margin: the cost gap between a unit's best and second-best school; small margins are
the units the answers have not settled, and the streets along them are the next ones to look up.

A district with an earlier map (locator_cfg.py `prior`, e.g. West Vancouver's 2018 trace) can give it a weak vote:
`prior_weight` is added to the cost of every school other than the one the earlier map shows for that unit, so far from
any answer (mountainside, parks) the earlier map stands, while near answers the answers win.

Usage: python3 scripts/locator_blocks.py 40
  -> data/raw/<sd>/blocks_elementary.geojson (School, Note), data/raw/<sd>/blocks_uncertain.geojson, LOOKUP_STREETS_BLOCKS.csv"""
import csv, heapq, json, sys
from collections import Counter, defaultdict
from pathlib import Path
from shapely import STRtree
from shapely.geometry import shape, mapping, Point
from shapely.ops import transform, unary_union, polygonize
from pyproj import Transformer
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import province
from locator_cfg import cfg, catchment_schools, region, land_ll

F = Transformer.from_crs(4326, 3005, always_xy=True).transform
B = Transformer.from_crs(3005, 4326, always_xy=True).transform
COST = {"alleyway": 0.5, "lane": 0.7, "strata": 0.7, "yield": 1, "local": 1, "restricted": 1, "unclassified": 1,
        "collector": 3, "arterial": 6, "highway": 15, "freeway": 15, "ramp": 15}
STEP = 1 / 150          # plus one unit of cost per 150 m between unit centres: nearer schools win ties
UNSURE = 1.0            # margin below which a unit is called unsettled


def prepare(sd):
    """Units (blocks and half-blocks), their graph, and the district's catchment schools."""
    ll = land_ll(sd)
    land = transform(F, ll).buffer(0)
    roads = []
    for f in json.load(open(ROOT / f"data/raw/basemap/{region(sd)}/roads.json"))["features"]:
        c = f["properties"].get("ROAD_CLASS")
        if c in COST:
            g = shape(f["geometry"])
            if g.intersects(ll):
                roads.append((transform(F, g), c, f["properties"].get("ROAD_NAME_FULL") or ""))
    net = unary_union([g for g, _, _ in roads] + [land.boundary])
    units = [p for p in polygonize(net) if land.contains(p.representative_point()) and p.area > 50]
    print(f"SD{sd}: {len(units)} blocks and half-blocks from {len(roads)} road pieces")
    tree = STRtree(units)
    # unit graph: neighbours share a street; crossing cost by the street's class
    rtree = STRtree([g for g, _, _ in roads])
    cent = [u.representative_point() for u in units]
    adj = defaultdict(list)
    for i, u in enumerate(units):
        for j in tree.query(u.buffer(1)):
            j = int(j)
            if j <= i:
                continue
            edge = u.boundary.intersection(units[j].boundary)
            if edge.length < 5:
                continue
            mid = edge.interpolate(0.5, normalized=True) if hasattr(edge, "interpolate") else edge.centroid
            near = [int(k) for k in rtree.query(mid.buffer(3))]
            c = max((COST[roads[k][1]] for k in near), default=1)
            w = c + cent[i].distance(cent[j]) * STEP
            adj[i].append((j, w)); adj[j].append((i, w))
    return dict(sd=sd, land=land, roads=roads, units=units, tree=tree, rtree=rtree, adj=adj, schools=catchment_schools(sd))


def unit_of(ctx, p):
    units, tree = ctx["units"], ctx["tree"]
    hit = [int(i) for i in tree.query(p) if units[int(i)].contains(p)]
    return hit[0] if hit else int(tree.nearest(p))   # on a street line: the nearest unit


def seeds(ctx, pts):
    """Answered units: each takes the majority school of the answers in it; a school's own site counts heavily."""
    votes = defaultdict(Counter)
    for lon, lat, sch in pts:
        votes[unit_of(ctx, Point(*F(lon, lat)))][sch] += 1
    for s in ctx["schools"]:
        votes[unit_of(ctx, Point(*F(s["lon"], s["lat"])))][s["name"]] += 5
    seed = {i: c.most_common(1)[0][0] for i, c in votes.items()}
    mixed = {i: dict(c) for i, c in votes.items() if len(c) > 1}
    return seed, mixed


def search(ctx, seed):
    """Multi-source search, one run per school so each unit knows every school's cost: {unit: [(cost, school)]}."""
    adj, best = ctx["adj"], {}
    for sch in sorted(set(seed.values())):
        dist = {i: 0.0 for i, s in seed.items() if s == sch}
        pq = [(0.0, i) for i in dist]
        heapq.heapify(pq)
        while pq:
            d, i = heapq.heappop(pq)
            if d > dist.get(i, 1e18):
                continue
            for j, w in adj[i]:
                if j in seed and seed[j] != sch:
                    continue          # another school's answered block is a wall
                nd = d + w
                if nd < dist.get(j, 1e18):
                    dist[j] = nd; heapq.heappush(pq, (nd, j))
        for i, d in dist.items():
            best.setdefault(i, []).append((d, sch))
    return best


def prior_labels(ctx):
    """The earlier map's school for each unit (most overlap), or {} if the district has none."""
    c = cfg(ctx["sd"])
    if not c.get("prior"):
        return {}
    name = {v: k for k, v in c["keys"].items()}
    polys = [(name[f["properties"]["key"]], transform(F, shape(f["geometry"]).buffer(0)))
             for f in json.load(open(ROOT / c["prior"]))["features"] if f["properties"]["key"] in name]
    pt = STRtree([g for _, g in polys])
    out = {}
    for i, u in enumerate(ctx["units"]):
        cand = [(polys[int(k)][1].intersection(u).area, polys[int(k)][0]) for k in pt.query(u)]
        cand = [x for x in cand if x[0] > 0]
        if cand:
            out[i] = max(cand)[1]
    return out


def decide(ctx, seed, best, prior=None, weight=0.0):
    """Each unit's school: least cost, plus `weight` for every school but the earlier map's there. Returns label, margin."""
    label, margin = {}, {}
    prior = prior or {}
    for i in range(len(ctx["units"])):
        if i in seed:
            label[i], margin[i] = seed[i], 99.0; continue
        c = best.get(i, [])
        if weight and i in prior:
            c = [(d + (0 if s == prior[i] else weight), s) for d, s in c]
        c = sorted(c)
        if not c:
            continue
        label[i] = c[0][1]
        margin[i] = (c[1][0] - c[0][0]) if len(c) > 1 else 99.0
    return label, margin


def areas_of(ctx, label):
    """School -> its area (units merged, merge slivers under 100 m2 dropped)."""
    by = defaultdict(list)
    for i, s in label.items():
        by[s].append(ctx["units"][i])
    out = {}
    for s, us in sorted(by.items()):
        g = unary_union([u.buffer(0.5) for u in us]).buffer(-0.5)
        out[s] = unary_union([q for q in getattr(g, "geoms", [g]) if q.area > 100])   # drop merge slivers
    return out


def main(sd):
    D = ROOT / f"data/raw/{sd}"
    c = cfg(sd)
    ctx = prepare(sd)
    units, roads, rtree = ctx["units"], ctx["roads"], ctx["rtree"]
    pts = json.load(open(D / "locator_points.json"))
    seed, mixed = seeds(ctx, pts)
    print(f"  {len(seed)} units answered; {len(mixed)} with answers for two schools (majority kept)")
    best = search(ctx, seed)
    weight = c.get("prior_weight", 0)
    label, margin = decide(ctx, seed, best, prior_labels(ctx) if weight else None, weight)

    n_ans = len(pts) - len(ctx["schools"])   # locator_points.json ends with one point per school site
    note = c.get("note") or ("Drawn from %s's School Locator answers for %d addresses, one city block at a time; lines follow "
                             "streets. Confirm with the district's School Locator." % (c.get("district", f"SD{sd}"), len(pts)))
    note = note.replace("{n}", str(n_ans))
    feats, report = [], {}
    S = {s["name"]: Point(*F(s["lon"], s["lat"])) for s in ctx["schools"]}
    keys = c.get("keys", {})
    for s, g in areas_of(ctx, label).items():
        parts = len(getattr(g, "geoms", [g]))
        report[s] = (round(g.area / 1e6, 2), parts, g.buffer(1).contains(S[s]))
        props = {"School": s, "Note": note}
        if s in keys:
            props = {"key": keys[s], **props}
        feats.append({"type": "Feature", "properties": props, "geometry": mapping(transform(B, g))})
    if c.get("keep"):   # areas mapped some other way (one-school municipalities): copied unchanged
        feats += [f for f in json.load(open(ROOT / c["out_extra"]))["features"] if f["properties"]["key"] in c["keep"]]
    json.dump({"type": "FeatureCollection", "features": feats}, open(D / "blocks_elementary.geojson", "w"))
    for s, (a, n, ok) in report.items():
        print(f"  {s:32s} {a:5.2f} km2  pieces {n}  school inside {ok}")

    # unsettled units and the streets along them
    uns = [i for i, m in margin.items() if m < UNSURE]
    json.dump({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"School": label[i], "margin": round(margin[i], 2)}, "geometry": mapping(transform(B, units[i]))}
        for i in uns]}, open(D / "blocks_uncertain.geojson", "w"))
    score = Counter()
    for i in uns:
        for k in rtree.query(units[i].buffer(3)):
            g, cl, nm = roads[int(k)]
            if nm and cl not in ("alleyway", "lane", "ramp", "freeway", "highway") and g.distance(units[i]) < 3:
                score[nm] += units[i].area
    done = set()
    import glob, re
    for page in glob.glob(str(D / "locator/*.html")):
        m = re.search(r"address ranges associated with <strong>([^<]+)</strong>", open(page, errors="replace").read())
        if m:
            done.add(m.group(1).lower())
    norm = lambda n: n.lower().strip()
    picks = [(nm, round(a / 1e4, 2)) for nm, a in score.most_common() if norm(nm) not in done][:10]
    with open(D / "LOOKUP_STREETS_BLOCKS.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["order", "street", "unsettled_ha_along"])
        for n, (nm, a) in enumerate(picks, 1):
            w.writerow([n, nm, a])
    tot = sum(units[i].area for i in label)
    print(f"  unsettled: {len(uns)} units, {sum(units[i].area for i in uns) / tot:.0%} of the land; next streets: "
          + ", ".join(f"{nm} ({a} ha)" for nm, a in picks[:6]))


if __name__ == "__main__":
    main(int(sys.argv[1]))
