"""Basemap regions for districts outside the hand-drawn ones: a box around each town's public schools.
Schools within ~12 km chain into one town; boxes are padded, kept apart from existing regions, and appended to
registry/regions.yaml (auto_sea: land/sea decided from BC's outline, no hand-placed sea points).
Usage: python3 auto_regions.py 57 48 46 ..."""
import json, sys, math
import yaml
from shapely.geometry import box, Point
from shapely.ops import unary_union
from common import ROOT, BUILD, load_yaml
from province import schools

LINK_KM, PAD, MIN_W, MIN_H = 12, 0.05, 0.16, 0.10


def main(sds):
    path = ROOT / "registry" / "regions.yaml"
    regs = load_yaml(path)
    taken = unary_union([box(*r["bbox"]) for r in regs])
    new = []
    for sd in sds:
        pts = [s for lv in ("elementary", "middle", "secondary") for s in schools(sd, lv)]
        groups = []
        for s in pts:  # single-linkage chaining
            hit = [g for g in groups if any(math.hypot((s["lon"] - t["lon"]) * 71, (s["lat"] - t["lat"]) * 111) < LINK_KM for t in g)]
            merged = [s] + [t for g in hit for t in g]
            groups = [g for g in groups if g not in hit] + [merged]
        for i, g in enumerate(sorted(groups, key=len, reverse=True)):
            if len(g) < 2:
                continue  # a lone rural school: overview only
            w, s_, e, n = min(t["lon"] for t in g), min(t["lat"] for t in g), max(t["lon"] for t in g), max(t["lat"] for t in g)
            cx, cy = (w + e) / 2, (s_ + n) / 2
            w, e = min(w - PAD, cx - MIN_W / 2), max(e + PAD, cx + MIN_W / 2)
            s_, n = min(s_ - PAD, cy - MIN_H / 2), max(n + PAD, cy + MIN_H / 2)
            b = box(w, s_, e, n)
            for _ in range(4):  # trim sides until the box stops where existing regions begin
                if b.intersection(taken).area <= 1e-9:
                    break
                o = max([r for r in getattr(taken, "geoms", [taken]) if r.intersection(b).area > 1e-9], key=lambda r: r.intersection(b).area)
                ow, os_, oe, on = o.bounds
                w, s_, e, n = b.bounds
                cands = [box(w, max(s_, on), e, n), box(w, s_, e, min(n, os_)), box(max(w, oe), s_, e, n), box(w, s_, min(e, ow), n)]
                cands = [c for c in cands if c.is_valid and c.area > 0 and c.intersection(o).area <= 1e-9]
                if not cands:
                    b = None; break
                b = max(cands, key=lambda c: c.area)
            if b is None or b.area < 0.004 or b.intersection(taken).area > 1e-9:
                continue  # existing regions already cover this town
            taken = taken.union(b)
            rid = f"sd{sd}" + (f"-{i + 1}" if i else "")
            new.append({"id": rid, "name": f"SD{sd} town {i + 1}", "bbox": [round(v, 3) for v in b.bounds], "auto_sea": True})
    with open(path, "a") as fh:
        for r in new:
            fh.write(f"- id: {r['id']}\n  name: {r['name']}\n  bbox: {r['bbox']}\n  auto_sea: true\n")
    for r in new:
        print(r["id"], r["bbox"])


if __name__ == "__main__":
    main([int(a) for a in sys.argv[1:]])
