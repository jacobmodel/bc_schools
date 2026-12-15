"""Leave-one-street-out check of the block search (locator_blocks.py) against a district's current map.

For each answered street: rebuild the blocks without that street's answers and score the share of its answered
addresses (the geocoded range ends, as locator_map.py places them) whose block gets the right school. The current
map (MAP=path, key field "key", locator_cfg keys) is scored on the same addresses; it was drawn with every answer,
so its score is in-sample. With an earlier map as a weak vote (locator_cfg `prior`), each weight in WEIGHTS is scored.

Usage: MAP=data/raw/45/wv_catchments_located.geojson [CFG='{"extend_m": 250}'] python3 scripts/locator_cv.py 45"""
import csv, json, os, re, sys, unicodedata
from collections import defaultdict
from pathlib import Path
from shapely import STRtree
from shapely.geometry import shape, Point
from shapely.ops import transform
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from geocode import geocode
from locator_cfg import cfg, all_public
import locator_blocks as lb

SD = int(sys.argv[1])
import locator_cfg
locator_cfg.DISTRICTS.setdefault(SD, {}).update(json.loads(os.environ.get("CFG", "{}")))   # try other settings
C = cfg(SD)
WEIGHTS = [float(w) for w in os.environ.get("WEIGHTS", "0,2,4,8,16,1e9").split(",")]
REACH = [None if r == "none" else float(r) for r in os.environ.get("REACH", "none").split(",")]   # see locator_blocks.decide
norm = lambda s: re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
                        .replace("ecole", "").replace("elementary", ""))
ctx = lb.prepare(SD)
by_norm = {norm(s["name"]): s for s in all_public(SD)}
by_norm.update({norm(s["name"]): s for s in ctx["schools"]})


def school_of(label):
    first = label.replace("\xa0", " ").split(";")[0]
    return by_norm[norm(re.sub(r"^[K\d]+\s*-\s*\d+\s+", "", first).strip())]["name"]


pts = []   # (lon, lat, school, street), as locator_map.py places them
for r in csv.DictReader(open(ROOT / f"data/raw/{SD}/locator_answers.csv")):
    if not r["elementary"]:
        continue
    for n in sorted({int(r["from"]), int(r["to"])}):
        g = geocode(f"{n} {r['street'].title()}, {C['city']}, BC")
        if g["status"] == "ok":
            pts.append((g["lon"], g["lat"], school_of(r["elementary"]), r["street"]))
at = defaultdict(set)
for lon, lat, sch, _ in pts:
    at[(round(lon, 6), round(lat, 6))].add(sch)
pts = [x for x in pts if len(at[(round(x[0], 6), round(x[1], 6))]) == 1]
streets = sorted({x[3] for x in pts})
print(f"{len(pts)} answered addresses on {len(streets)} streets")
unit = [lb.unit_of(ctx, Point(*lb.F(lon, lat))) for lon, lat, _, _ in pts]
prior = lb.prior_labels(ctx)


def map_lookup(path):
    name = {v: k for k, v in C.get("keys", {}).items()}
    polys = [(name.get(f["properties"]["key"], f["properties"]["key"]), transform(lb.F, shape(f["geometry"]).buffer(0)))
             for f in json.load(open(ROOT / path))["features"]]
    t = STRtree([g for _, g in polys])
    out = []
    for lon, lat, _, _ in pts:
        p = Point(*lb.F(lon, lat))
        hit = [polys[int(i)][0] for i in t.query(p) if polys[int(i)][1].contains(p)]
        out.append(hit[0] if hit else polys[int(t.nearest(p))][0])
    return out


def score(pred, idx):
    return sum(pred[i] == pts[i][2] for i in idx), len(idx)


res = defaultdict(lambda: defaultdict(lambda: [0, 0]))   # method -> street -> [right, n]
for street in streets + [None]:   # None: every answer in (in-sample)
    keep = [(lon, lat, s) for lon, lat, s, st in pts if st != street]
    seed, _ = lb.seeds(ctx, keep)
    best = lb.search(ctx, seed)
    idx = [i for i, x in enumerate(pts) if x[3] == street or street is None]
    for w in WEIGHTS:
        for rc in REACH:
            label, _ = lb.decide(ctx, seed, best, prior, w, rc)
            pred = {i: label.get(unit[i]) for i in idx}
            r, n = score(pred, idx)
            res[f"blocks w={w:g}" + (f" r={rc:g}" if rc is not None else "")][street or "*all*"] = [r, n]
for nm, path in (("current map", os.environ.get("MAP")), ("earlier map (prior)", C.get("prior"))):
    if path:
        pred = dict(enumerate(map_lookup(path)))
        for street in streets:
            res[nm][street] = list(score(pred, [i for i, x in enumerate(pts) if x[3] == street]))
        res[nm]["*all*"] = list(score(pred, range(len(pts))))

print(f"\n{'method':24s} {'held-out (pooled)':>18s} {'mean per street':>16s} {'in-sample':>10s}")
for m, d in res.items():
    rs = [v for k, v in d.items() if k != "*all*"]
    pooled = sum(r for r, _ in rs) / sum(n for _, n in rs)
    per = sum(r / n for r, n in rs) / len(rs)
    print(f"{m:24s} {pooled:17.1%} {per:16.1%} {d['*all*'][0] / d['*all*'][1]:10.1%}")
print("\nper street (held-out right / n):")
ms = list(res)
print(f"{'street':18s}" + "".join(f"{m[:14]:>15s}" for m in ms))
for s in streets:
    print(f"{s:18s}" + "".join(f"{res[m][s][0]:>9d}/{res[m][s][1]:<5d}" for m in ms))
json.dump({m: dict(d) for m, d in res.items()}, open(os.environ.get("OUT", "/dev/null"), "w"))
