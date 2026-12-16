"""Offline street-name index for the demo's search box (the artifact cannot call a geocoder).
In: data/raw/basemap/metro/{roads,municipalities}.json  Out: data/build/streets_metro.json
[[name, municipality_index, west, south, east, north], ...] + municipality names."""
import json
from shapely.geometry import shape, Point
from shapely.strtree import STRtree
from common import RAW, BUILD, dump_json, road_features

SKIP = {"trail", "alleyway", "lane", "driveway", "water", "ferry", "pedestrian", "restricted", "service"}


def main(tag="metro"):
    munis = [(f["properties"]["ADMIN_AREA_ABBREVIATION"], shape(f["geometry"]).buffer(0))
             for f in (json.load(open(RAW / "basemap" / tag / "municipalities.json"))["features"]
                       if (RAW / "basemap" / tag / "municipalities.json").exists() else [])]  # rural regions: none
    tree = STRtree([g for _, g in munis])
    names = [n for n, _ in munis]
    acc = {}
    for f in road_features([tag]):
        p = f["properties"]
        nm = (p.get("ROAD_NAME_FULL") or "").strip()
        if not nm or p["ROAD_CLASS"] in SKIP or f["geom"] is None:
            continue
        g = f["geom"]
        pt = g.interpolate(0.5, normalized=True)
        hits = [i for i in tree.query(pt) if munis[i][1].contains(pt)]
        mi = int(hits[0]) if hits else -1
        b = g.bounds
        k = (nm, mi)
        if k in acc:
            a = acc[k]
            acc[k] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
        else:
            acc[k] = list(b)
    def tc(n):
        return " ".join(w.lower() if w[:1].isdigit() else w.capitalize() for w in n.split())
    rows = [[tc(nm), mi] + [round(v, 4) for v in bb] for (nm, mi), bb in acc.items()]
    rows.sort(key=lambda r: (r[0], r[1]))
    dump_json({"munis": names + ["(unincorporated)"], "streets": [r if r[1] >= 0 else r[:1] + [len(names)] + r[2:] for r in rows]},
              BUILD / f"streets_{tag}.json")
    print(len(rows), (BUILD / f"streets_{tag}.json").stat().st_size // 1024, "KB")


if __name__ == "__main__":
    import sys
    main(*(sys.argv[1:2] or ["metro"]))
