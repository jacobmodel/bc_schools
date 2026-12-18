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
import csv, heapq, json, os, sys
from collections import Counter, defaultdict
from pathlib import Path
from shapely import STRtree
from shapely.geometry import shape, mapping, Point
from shapely.ops import transform, unary_union, polygonize, linemerge
import province
from common import road_features, proj, ROOT
from locator_cfg import cfg, catchment_schools, region, land_ll

LEVEL = os.environ.get("LEVEL", "elementary")   # secondary|middle: from locator_points_<level>.json (locator_map.py LEVEL=...)
SUF = "" if LEVEL == "elementary" else "_" + LEVEL

F = proj(4326, 3005)
B = proj(3005, 4326)
COST = {"alleyway": 0.5, "lane": 0.7, "strata": 0.7, "yield": 1, "local": 1, "restricted": 1, "unclassified": 1,
        "collector": 3, "arterial": 6, "highway": 15, "freeway": 15, "ramp": 15}
STEP = 1 / 150          # plus one unit of cost per 150 m between unit centres: nearer schools win ties
UNSURE = 1.0            # margin below which a unit is called unsettled


def extend_dead_ends(net, reach):
    """Cul-de-sacs and dead ends leave blocks open (polygonize ignores them), so a hillside of winding streets comes out
    as a few huge units. Carry each dead end straight on, up to `reach` m, to the first line it meets."""
    from shapely.geometry import LineString
    segs = list(getattr(net, "geoms", [net]))
    ends = Counter()
    for g in segs:
        cs = g.coords
        ends[tuple(round(v, 2) for v in cs[0])] += 1; ends[tuple(round(v, 2) for v in cs[-1])] += 1
    t = STRtree(segs)
    add = []
    for g in segs:
        cs = list(g.coords)
        for end, prev in ((cs[0], cs[1]), (cs[-1], cs[-2])):
            if ends[tuple(round(v, 2) for v in end)] != 1:
                continue
            dx, dy = end[0] - prev[0], end[1] - prev[1]
            d = (dx * dx + dy * dy) ** 0.5
            if d < 1e-6:
                continue
            ray = LineString([end, (end[0] + dx / d * reach, end[1] + dy / d * reach)])
            p0 = Point(end)
            hits = [ray.intersection(segs[int(k)]) for k in t.query(ray) if segs[int(k)] is not g]
            hits = [q for h in hits if not h.is_empty for q in getattr(h, "geoms", [h]) if q.distance(p0) > 0.5]
            if hits:
                q = min(hits, key=p0.distance)
                add.append(LineString([end, q.coords[0]]))
    return unary_union(segs + add)


def split_by_answers(units, sd):
    """Where the streets leave a long unit (a waterfront strip, a hillside of cul-de-sacs) holding several answered
    addresses, split it between them (nearest address), so each answer can hold its own lot. Uses where the addresses
    are, not which school they were given."""
    from shapely.geometry import MultiPoint
    from shapely.ops import voronoi_diagram
    pts = {(round(x), round(y)) for x, y in (F(lon, lat) for lon, lat, _ in json.load(open(ROOT / f"data/raw/{sd}/locator_points.json")))}
    pts = [Point(*q) for q in pts]
    pt = STRtree(pts)
    out = []
    for u in units:
        inside = [pts[int(k)] for k in pt.query(u) if u.contains(pts[int(k)])]
        if len(inside) < 2:
            out.append(u); continue
        for c in voronoi_diagram(MultiPoint(inside), envelope=u.envelope.buffer(10)).geoms:
            g = c.intersection(u)
            out += [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon" and q.area > 20]
    return out


def prepare(sd):
    """Units (blocks and half-blocks), their graph, and the district's catchment schools."""
    c_ = cfg(sd)
    cost = {**COST, **c_.get("extra_classes", {})}
    ll = land_ll(sd)
    land = transform(F, ll).buffer(0)
    roads = []
    for f in road_features([region(sd)]):
        c = f["properties"].get("ROAD_CLASS")
        if c in cost:
            g = f["geom"]
            if g.intersects(ll):
                roads.append((transform(F, g), c, f["properties"].get("ROAD_NAME_FULL") or ""))
    net = unary_union([g for g, _, _ in roads] + [land.boundary])
    if c_.get("extend_m"):
        net = extend_dead_ends(net, c_["extend_m"])
    if c_.get("prior_cut"):   # the earlier map's lines cut units too, so each unit lies in one of its catchments
        pl = unary_union([g.boundary for _, g in prior_polys(sd, land)])
        net = unary_union([net, pl.intersection(land.buffer(1))])
    units = [p for p in polygonize(net) if land.contains(p.representative_point()) and p.area > 50]
    if c_.get("split_answers"):
        units = split_by_answers(units, sd)
    print(f"SD{sd}: {len(units)} blocks and half-blocks from {len(roads)} road pieces")
    tree = STRtree(units)
    # unit graph: neighbours share a street; crossing cost by the street's class
    rtree = STRtree([g for g, _, _ in roads])
    cent = [u.representative_point() for u in units]
    adj = defaultdict(list)
    elen = {}   # (i, j) -> length of the street the two units share (smoothing weights)
    loose = bool(c_.get("split_answers") or c_.get("prior_cut"))
    for i, u in enumerate(units):
        for j in tree.query(u.buffer(1)):
            j = int(j)
            if j <= i:
                continue
            edge = u.boundary.intersection(units[j].boundary)
            if edge.length < 5 and loose:   # split units' edges carry extra vertices, so exact overlay misses them
                edge = units[j].boundary.intersection(u.buffer(0.5))
                edge = linemerge(edge) if edge.geom_type == "MultiLineString" else edge
            if edge.length < 5:
                continue
            mid = edge.interpolate(0.5, normalized=True) if hasattr(edge, "interpolate") else edge.centroid
            near = [int(k) for k in rtree.query(mid.buffer(3))]
            c = max((cost[roads[k][1]] for k in near), default=1)
            w = c + cent[i].distance(cent[j]) * STEP
            adj[i].append((j, w)); adj[j].append((i, w))
            elen[(i, j)] = elen[(j, i)] = edge.length
    return dict(sd=sd, land=land, roads=roads, units=units, tree=tree, rtree=rtree, adj=adj, elen=elen, schools=catchment_schools(sd, LEVEL))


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


_PRIOR = {}


def prior_polys(sd, land):
    """The earlier map's catchments (school name, geometry), stretched over all the land it leaves out (mountainside,
    parks): each spot takes the nearest catchment, as the earlier map's own fill did."""
    if sd in _PRIOR:
        return _PRIOR[sd]
    from shapely.geometry import MultiPoint
    from shapely.ops import voronoi_diagram
    c = cfg(sd)
    name = {v: k for k, v in c["keys"].items()}
    polys = [(name[f["properties"]["key"]], transform(F, shape(f["geometry"]).buffer(0)))
             for f in json.load(open(ROOT / c["prior"]))["features"] if f["properties"]["key"] in name]
    mapped = unary_union([g for _, g in polys])
    seeds_ = {}
    for s, g in polys:   # points every 25 m along each catchment's edge
        for ring in [p.exterior for p in getattr(g, "geoms", [g])]:
            for t in range(0, int(ring.length), 25):
                q = ring.interpolate(t)
                seeds_.setdefault((round(q.x), round(q.y)), s)
    pts = [Point(*k) for k in seeds_]
    lab = list(seeds_.values())
    pt = STRtree(pts)
    rest = defaultdict(list)
    for cell in voronoi_diagram(MultiPoint(pts), envelope=land.envelope.buffer(1000)).geoms:
        k = next((int(k) for k in pt.query(cell) if cell.contains(pts[int(k)])), None)
        if k is not None:
            rest[lab[k]].append(cell)
    outside = land.difference(mapped)
    out = [(s, g.union(unary_union(rest.get(s, [])).intersection(outside)).buffer(0)) for s, g in polys]
    _PRIOR[sd] = out
    return out


def prior_labels(ctx):
    """The earlier map's school for each unit (most overlap), or {} if the district has none."""
    c = cfg(ctx["sd"])
    if not c.get("prior"):
        return {}
    polys = prior_polys(ctx["sd"], ctx["land"])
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
            continue   # no school reaches it: an island or a pocket cut off by water; left out, as the earlier map does
        label[i] = c[0][1]
        margin[i] = (c[1][0] - c[0][0]) if len(c) > 1 else 99.0
    if weight:
        stray(ctx, label, seed)
    sm = cfg(ctx["sd"]).get("smooth")
    if sm:
        smooth(ctx, label, seed, sm)
    return label, margin


def smooth(ctx, label, seed, share, rounds=6):
    """Majority filter along shared streets: a unit with no answer whose street frontage is mostly (more than `share`)
    shared with one other school's units joins that school. Removes one-block notches and spurs where no answer pins
    the line, so lines run along fewer, longer streets. Answered units never change."""
    adj, elen = ctx["adj"], ctx["elen"]
    for _ in range(rounds):
        changed = 0
        for i in list(label):
            if i in seed:
                continue
            by = Counter()
            for j, _ in adj[i]:
                if j in label:
                    by[label[j]] += elen.get((i, j), 0)
            tot = sum(by.values())
            if not tot:
                continue
            s, l = by.most_common(1)[0]
            if s != label[i] and l > share * tot:
                label[i] = s; changed += 1
        if not changed:
            break


def stray(ctx, label, seed):
    """With the earlier map's vote, a few units can end up cut off from the rest of their school's area. A connected
    group of units holding neither an answer nor the site of its school joins the school it borders most."""
    adj = ctx["adj"]
    for _ in range(10):
        seen, changed = set(), False
        for i0 in list(label):
            if i0 in seen:
                continue
            s, comp, st = label[i0], [i0], [i0]
            seen.add(i0)
            while st:
                i = st.pop()
                for j, _ in adj[i]:
                    if j not in seen and label.get(j) == s:
                        seen.add(j); comp.append(j); st.append(j)
            if any(seed.get(i) == s for i in comp):
                continue
            border = Counter(label[j] for i in comp for j, _ in adj[i] if j in label and label[j] != s)
            if border:
                for i in comp:
                    label[i] = border.most_common(1)[0][0]
                changed = True
        if not changed:
            break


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
    pts = json.load(open(D / f"locator_points{SUF}.json"))
    seed, mixed = seeds(ctx, pts)
    print(f"  {len(seed)} units answered; {len(mixed)} with answers for two schools (majority kept)")
    best = search(ctx, seed)
    weight = c.get("prior_weight", 0) if LEVEL == "elementary" else 0   # earlier maps are elementary maps
    label, margin = decide(ctx, seed, best, prior_labels(ctx) if weight else None, weight)

    n_ans = len(pts) - len(ctx["schools"])   # locator_points.json ends with one point per school site
    note = c.get("note") or ("Drawn from %s's School Locator answers for %d addresses, one city block at a time; lines follow "
                             "streets. Confirm with the district's School Locator." % (c.get("district", f"SD{sd}"), len(pts)))
    note = note.replace("{n}", str(n_ans))
    feats, report = [], {}
    S = {s["name"]: Point(*F(s["lon"], s["lat"])) for s in ctx["schools"]}
    keys = c.get("keys", {})
    keep = None
    if c.get("clip_settled"):   # only where people live: mountain and forest blocks have no streets to follow
        keep = transform(F, province.settled().intersection(province.district_geom(sd))).buffer(c["clip_settled"])
    for s, g in areas_of(ctx, label).items():
        if keep is not None:
            g = g.intersection(keep)
            g = unary_union([q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon" and q.area > 500])
        parts = len(getattr(g, "geoms", [g]))
        report[s] = (round(g.area / 1e6, 2), parts, g.buffer(1).contains(S[s]))
        props = {"School": s, "Note": note}
        if s in keys:
            props = {"key": keys[s], **props}
        feats.append({"type": "Feature", "properties": props, "geometry": mapping(transform(B, g))})
    if c.get("keep") and LEVEL == "elementary":   # areas mapped some other way (one-school municipalities): copied unchanged
        feats += [f for f in json.load(open(ROOT / c["out_extra"]))["features"] if f["properties"]["key"] in c["keep"]]
    json.dump({"type": "FeatureCollection", "features": feats}, open(D / f"blocks_{LEVEL}.geojson", "w"))
    for s, (a, n, ok) in report.items():
        print(f"  {s:32s} {a:5.2f} km2  pieces {n}  school inside {ok}")

    if LEVEL != "elementary":   # street suggestions come from the elementary map
        return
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
