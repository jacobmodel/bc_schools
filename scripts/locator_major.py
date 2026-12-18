"""Major streets (arterial / collector) in a district that no School Locator answer covers yet, ranked by how much
housing lines them and how many current block-map school areas they pass through.

Long through-streets are cheap to look up (one saved page) and sample many blocks at once, so they lift the map
evenly, not only at borders. Usage: python3 scripts/locator_major.py 43"""
from common import ROOT
import csv, glob, json, re, sys
from collections import defaultdict
from shapely import STRtree
from shapely.geometry import shape
from shapely.ops import transform, unary_union
from locator_streets import roads_index, SKIP
from locator_borders import F, B

sd = int(sys.argv[1]); D = ROOT / f"data/raw/{sd}"
fs = json.load(open(D / "blocks_elementary.geojson"))["features"]
areas = defaultdict(list)
for f in fs:
    areas[f["properties"]["School"]].append(transform(F, shape(f["geometry"]).buffer(0)))
areas = {k: unary_union(v).buffer(0) for k, v in areas.items()}
land_ll = transform(B, unary_union(list(areas.values())))
done = {re.search(r"associated with <strong>([^<]+)</strong>", open(p, errors="replace").read()).group(1).lower()
        for p in glob.glob(str(D / "locator/*.html"))}
for extra in ("locator_whole_streets.csv",):
    if (D / extra).exists():
        done |= {r["street"].lower() for r in csv.DictReader(open(D / extra))}
if (D / "locator_not_found.txt").exists():
    done |= {l.strip().lower() for l in open(D / "locator_not_found.txt") if l.strip() and not l.startswith("#")}
norm = lambda s: re.sub(r"\s+", " ", s.lower().replace(".", "")).replace("street", "st").replace("avenue", "ave").strip()
done = {norm(d) for d in done}
homes, major, cls = [], defaultdict(list), {}
for env, rf in roads_index():
    if not env.intersects(land_ll):
        continue
    for f in rf:
        p = f["properties"]; g = shape(f["geometry"])
        if not g.intersects(land_ll):
            continue
        G = transform(F, g)
        if p.get("ROAD_CLASS") in ("local", "strata"):
            homes.append(G)
        nm = p.get("ROAD_NAME_FULL")
        if nm and not SKIP.search(nm) and p.get("ROAD_CLASS") in ("arterial", "collector"):
            major[nm].append(G); cls[nm] = p["ROAD_CLASS"]
ht = STRtree(homes)
rows = []
for nm, gs in major.items():
    if norm(nm) in done:
        continue
    g = unary_union(gs)
    if g.length < 400:
        continue
    b = g.buffer(150)
    housing = sum(homes[int(i)].intersection(b).length for i in ht.query(b)) / 1000
    schools = sorted({k for k, a in areas.items() if a.intersection(g).length > 100})
    rows.append((round(housing * len(schools) ** 0.5, 1), nm, cls[nm], round(g.length / 1000, 1), round(housing, 1), schools))
rows.sort(reverse=True)
out = D / "LOOKUP_STREETS_major.csv"
with open(out, "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["rank", "street", "class", "km", "housing_km_within_150m", "schools"])
    for i, r in enumerate(rows, 1):
        w.writerow([i, r[1], r[2], r[3], r[4], "; ".join(r[5])])
print(f"{len(rows)} major streets not yet looked up; top 15:")
for i, r in enumerate(rows[:15], 1):
    print(f"{i:2d}. {r[1]:28s} {r[2]:9s} {r[3]:4.1f} km  homes {r[4]:5.1f} km  {len(r[5])} schools: {', '.join(s.replace(' Elementary','') for s in r[5])[:90]}")
