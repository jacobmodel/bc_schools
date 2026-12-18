"""Which School Locator streets to look up so every school border is measured at least once.

The block map (locator_blocks.py -> data/raw/<sd>/blocks_elementary.geojson) gives each pair of neighbouring schools
a shared border. A border is "seen" once some searched street has two neighbouring address ranges that go to those two
schools: the locator itself has said where that line crosses. Unseen borders are only the method's guess. This picks,
greedily, the residential street that crosses the most unseen borders (ties to the shorter street), until every unseen
border with homes along it has a street, so one lookup each turns guessed lines into measured ones.

Only borders with homes along them count (at least HOMES_M of local/strata/alley street within 150 m of the border),
and a street "crosses" a border where it meets the border line (within 25 m); a border no street crosses gets the street
that runs closest alongside it (within 80 m) instead.

Usage: python3 scripts/locator_borders.py 43  ->  data/raw/<sd>/LOOKUP_STREETS_borders.csv and a summary"""
from common import proj, ROOT
import csv, glob, json, re, sys, unicodedata
from collections import defaultdict
from shapely import STRtree
from shapely.geometry import shape
from shapely.ops import transform, unary_union, linemerge
from locator_streets import roads_index, SKIP

F, B = proj(4326, 3005), proj(3005, 4326)
MIN_BORDER, CROSS, ALONG, HOMES_M = 100, 25, 80, 300
norm = lambda s: re.sub(r"[^a-z]", "", re.sub(r"ecole|elementary|community|school|primary", "",
                        unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()))
lv = lambda s: re.sub(r"^[K\d]+\s*-\s*\d+\s+", "", s.replace("\xa0", " ")).strip()


def main(sd):
    D = ROOT / f"data/raw/{sd}"
    fs = json.load(open(D / "blocks_elementary.geojson"))["features"]
    areas = defaultdict(list)
    for f in fs:
        areas[f["properties"]["School"]].append(transform(F, shape(f["geometry"]).buffer(0)))
    areas = {k: unary_union(v).buffer(0) for k, v in areas.items()}
    names = list(areas)
    # residential streets, for the homes test and as candidates
    land_ll = transform(B, unary_union(list(areas.values())))
    homes, streets = [], defaultdict(list)
    for env, rf in roads_index():
        if not env.intersects(land_ll):
            continue
        for f in rf:
            p = f["properties"]; g = shape(f["geometry"])
            if not g.intersects(land_ll):
                continue
            G = transform(F, g)
            if p.get("ROAD_CLASS") in ("local", "strata", "alleyway"):
                homes.append(G)
            nm = p.get("ROAD_NAME_FULL")
            if nm and not SKIP.search(nm) and p.get("ROAD_CLASS") in ("local", "collector", "arterial", "strata"):
                streets[nm].append(G)
    ht = STRtree(homes)
    def homey(line):
        b = line.buffer(150)
        return sum(homes[int(i)].intersection(b).length for i in ht.query(b)) >= HOMES_M
    # borders between neighbouring schools
    borders = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            L = areas[a].boundary.intersection(areas[b].buffer(3))
            L = linemerge(L) if L.geom_type == "MultiLineString" else L
            if L.length >= MIN_BORDER and homey(L):
                borders[(a, b)] = L
    # seen: two neighbouring answered ranges on one street side, for different schools
    by = defaultdict(list)
    for r in csv.DictReader(open(D / "locator_answers.csv")):
        if r["elementary"]:
            by[(r["street"], r["side"])].append(r)
    seen = set()
    for rs in by.values():
        rs.sort(key=lambda r: int(r["from"]))
        for x, y in zip(rs, rs[1:]):
            ea, eb = norm(lv(x["elementary"])), norm(lv(y["elementary"]))
            if ea != eb:
                seen.add(frozenset((ea, eb)))
    unseen = {k: L for k, L in borders.items() if frozenset((norm(k[0]), norm(k[1]))) not in seen}
    print(f"SD{sd}: {len(borders)} school borders with homes along them; {len(borders) - len(unseen)} seen by an answered "
          f"street; {len(unseen)} unseen")
    done = {re.search(r"associated with <strong>([^<]+)</strong>", open(p, errors="replace").read()).group(1).lower()
            for p in glob.glob(str(D / "locator/*.html"))}
    ws = D / "locator_whole_streets.csv"
    if ws.exists():
        done |= {r["street"].lower() for r in csv.DictReader(open(ws))}
    nf = D / "locator_not_found.txt"   # street names the user searched for and the locator doesn't list
    if nf.exists():
        done |= {l.strip().lower() for l in open(nf) if l.strip() and not l.startswith("#")}
    keys = list(unseen); lines = [unseen[k] for k in keys]; bt = STRtree(lines)
    cand = {}
    for nm, gs in streets.items():
        if nm.lower() in done:
            continue
        g = unary_union(gs)
        cross = {int(i) for i in bt.query(g, predicate="dwithin", distance=CROSS)
                 if g.intersection(lines[int(i)].buffer(CROSS)).length < 0.8 * lines[int(i)].length}  # crosses, not just shares
        if cross:
            cand[nm] = (cross, g, "crosses")
    # borders no street crosses: the street running closest alongside
    crossed = set().union(*[c for c, _, _ in cand.values()]) if cand else set()
    for i in set(range(len(keys))) - crossed:
        best = None
        for nm, gs in streets.items():
            if nm.lower() in done:
                continue
            g = unary_union(gs)
            d = g.distance(lines[i])
            if d <= ALONG and (best is None or d < best[0]):
                best = (d, nm, g)
        if best:
            c = cand.setdefault(best[1], (set(), best[2], "runs along"))
            c[0].add(i)
    mun = [(f["properties"].get("ADMIN_AREA_ABBREVIATION"), transform(F, shape(f["geometry"])))
           for f in json.load(open(ROOT / "data/raw/basemap/metro/municipalities.json"))["features"]]
    covered, picks = set(), []
    while True:
        best = max(cand.items(), key=lambda kv: (len(kv[1][0] - covered), -kv[1][1].length), default=None)
        if not best or not (best[1][0] - covered):
            break
        nm, (cov, g, how) = best
        new = cov - covered; covered |= new
        near = unary_union([lines[i] for i in new]).buffer(CROSS + 10)
        cities = sorted({c for c, m in mun if m.intersection(g).intersection(near).length > 5}) or \
                 sorted({c for c, m in mun if m.intersects(g)})
        pairs = "; ".join(" / ".join(re.sub(r"^Ecole |^École | Elementary| Community School| Elementary School", "", s)
                                    for s in keys[i]) for i in sorted(new))
        picks.append((nm, "/".join(cities), len(new), how, pairs))
        del cand[nm]
    with open(D / "LOOKUP_STREETS_borders.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["order", "street", "city", "new_borders", "how", "borders (school / school)"])
        for i, p in enumerate(picks, 1):
            w.writerow([i, *p])
    left = len(keys) - len(covered)
    print(f"{len(picks)} streets measure {len(covered)} of the {len(keys)} unseen borders"
          + (f" ({left} have no street near them)" if left else ""))
    for i, p in enumerate(picks, 1):
        print(f"{i:2d}. {p[0]:24s} {p[1]:28s} +{p[2]}  {p[3]:10s} {p[4][:90]}")


if __name__ == "__main__":
    main(int(sys.argv[1]))
