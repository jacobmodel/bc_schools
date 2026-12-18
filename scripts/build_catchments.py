"""Per-district catchment ingest → data/build/catchments/<sd>.geojson + validation report.

For every registry entry with quality official|traced: load source, make_valid, join keys to BCGW
schools (via overrides), attach Fraser fields, validate (point-in-own-polygon, pairwise overlaps
< 600 m², enclosed gaps), simplify ~1 m, re-check overlaps, and write.
Traced districts are clipped against neighbouring official polygons first (§4.3 step 4).
"""
import csv, json, re, sys, xml.etree.ElementTree as ET
from datetime import datetime
from shapely.geometry import shape, mapping, Point, Polygon, MultiPolygon
from shapely.ops import unary_union
from shapely.validation import make_valid
from shapely import set_precision
from common import ROOT, BUILD, load_yaml, dump_json, to_local_m
from match_schools import norm, load_overrides
from parse_fraser import fold

KML = "{http://www.opengis.net/kml/2.2}"
SIMPLIFY = 0.000008     # ~1 m. 0.00004 produced 2,600 m² overlaps in SD44.
MAX_OVERLAP_M2 = 600
GAP_REPORT_M2 = 300


def polys_only(g):
    g = make_valid(g)
    if g.geom_type == "GeometryCollection":
        g = unary_union([p for p in g.geoms if p.geom_type in ("Polygon", "MultiPolygon")])
    return g


def read_kml(path, key_field, feeder_field=None):
    out = []
    for pm in ET.parse(path).getroot().iter(KML + "Placemark"):
        attrs = {e.get("name"): (e.text or "").strip() for e in pm.iter(KML + "SimpleData")}
        polys = []
        for pg in pm.iter(KML + "Polygon"):
            rings = []
            for tag in ("outerBoundaryIs", "innerBoundaryIs"):
                for b in pg.iter(KML + tag):
                    for c in b.iter(KML + "coordinates"):
                        pts = [tuple(map(float, t.split(",")[:2])) for t in c.text.split()]
                        rings.append((tag, pts))
            outer = [r for t, r in rings if t == "outerBoundaryIs"][0]
            polys.append(Polygon(outer, [r for t, r in rings if t == "innerBoundaryIs"]))
        g = polys[0] if len(polys) == 1 else MultiPolygon(polys)
        led = attrs.get("LastEditDate") or ""
        out.append({"key": attrs[key_field], "geom": polys_only(g),
                    "feeder": (attrs.get(feeder_field) or "").title() if feeder_field else None,
                    "edited": f"{led[:4]}-{led[4:6]}-{led[6:8]}" if len(led) >= 8 else None})
    return out


def read_geojson(path, key_field, key_map=None):
    """One item per key: several features with the same key (multi-part catchments) are dissolved.
    key_map (registry) renames keys first, e.g. Delta's "Bussed to Holly Elementary" area joins Holly."""
    d = json.load(open(path, encoding="utf-8"))
    groups = {}
    for f in d["features"]:
        k = (f["properties"].get(key_field) or "").strip()
        k = (key_map or {}).get(k, k)
        if k and f.get("geometry"):
            groups.setdefault(k, []).append(make_valid(shape(f["geometry"])))
    return [{"key": k, "geom": polys_only(unary_union(gs)), "feeder": None, "edited": None, "label": None}
            for k, gs in groups.items()]


def overlaps(items, lat0):
    res = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i]["geom"], items[j]["geom"]
            if a.intersects(b):
                ar = to_local_m(a.intersection(b), lat0).area
                if ar > 0.5:
                    res.append((items[i]["key"], items[j]["key"], ar))
    return sorted(res, key=lambda t: -t[2])


def gaps(items, lat0):
    u = unary_union([it["geom"] for it in items])
    holes = []
    for p in getattr(u, "geoms", [u]):
        for r in p.interiors:
            a = to_local_m(Polygon(r), lat0).area
            if a > GAP_REPORT_M2:
                holes.append((Polygon(r).representative_point().coords[0], a))
    return holes


def main():
    reg = load_yaml(ROOT / "registry" / "districts.yaml")
    schools = json.loads((BUILD / "schools.json").read_text())
    ov = {(o["sd"], o["key_or_fraser_name"]): o["bcgw_name"] for o in load_overrides() if o["kind"] == "catchment"}
    notes = {(r["sd"], r["key"]): r["note"] for r in csv.DictReader(open(ROOT / "registry" / "catchment_notes.csv", encoding="utf-8"))}
    report = [f"# Catchment validation ({datetime.now():%Y-%m-%d})", ""]
    built = {}
    # official first so traced districts can be clipped against them
    # (districts with no "raw" file are built by province.py from registry/province.yaml)
    for e in sorted([e for e in reg if e["quality"] in ("official", "traced", "located") and e.get("raw")], key=lambda e: e["quality"] != "official"):
        sd, q = e["sd"], e["quality"]
        src = ROOT / e["raw"]
        items = read_kml(src, e["key_field"], e.get("feeder_field")) if e["format"] == "kml" else read_geojson(src, e["key_field"], e.get("key_map"))
        lat0 = items[0]["geom"].centroid.y
        report += [f"## SD{sd} {e['name']} — {q}", "", f"- source: {e['source']}", f"- catchments: {len(items)}"]

        if q == "traced":  # clip against neighbouring official polygons
            official = unary_union([it["geom"] for b in built.values() if b["quality"] == "official" for it in b["items"]])
            for it in items:
                before = it["geom"]
                if before.intersects(official):
                    it["geom"] = polys_only(before.difference(official))
                    report.append(f"- clipped {it['key']} against official neighbours: "
                                  f"-{to_local_m(before, lat0).area - to_local_m(it['geom'], lat0).area:,.0f} m²")
        # resolve overlaps among traced polygons: earlier key keeps the area
        if True:  # resolve overlaps (slivers in official data too): earlier key keeps the area
            for i, it in enumerate(items):
                for jt in items[i + 1:]:
                    if it["geom"].intersects(jt["geom"]) and to_local_m(it["geom"].intersection(jt["geom"]), lat0).area > 0.5:
                        jt["geom"] = polys_only(jt["geom"].difference(it["geom"]))

        ov_raw = overlaps(items, lat0)
        report.append(f"- raw overlaps > 0.5 m²: {len(ov_raw)}; max {ov_raw[0][2]:,.0f} m²" if ov_raw else "- raw overlaps: none")
        for it in items:
            it["geom"] = polys_only(set_precision(it["geom"].simplify(SIMPLIFY, preserve_topology=True), 1e-6))
        ov_s = overlaps(items, lat0)
        bad = [o for o in ov_s if o[2] >= MAX_OVERLAP_M2]
        report.append(f"- simplified overlaps: {len(ov_s)}; max {ov_s[0][2]:,.0f} m²" if ov_s else "- simplified overlaps: none")
        report.append(f"- overlaps ≥ {MAX_OVERLAP_M2} m²: " + ("; ".join(f"{a}/{b} {m:,.0f}" for a, b, m in bad) if bad else "none ✅"))
        gp = gaps(items, lat0)
        report.append(f"- enclosed gaps > {GAP_REPORT_M2} m²: " + ("; ".join(f"{a:,.0f} m² near {c[1]:.5f},{c[0]:.5f}" for c, a in gp) if gp else "none ✅"))

        # join to schools
        sd_schools = [s for s in schools if s["sd"] == sd]
        feats, inside_fail = [], []
        for it in items:
            k = it["key"]
            target = ov.get((str(sd), k))
            sch = None
            if target:
                sch = next((s for s in sd_schools if s["name"] == target), None)
            if sch is None:
                kn = norm(k)
                sch = next((s for s in sd_schools if s["category"] == "Public School" and norm(s["name"]) == kn), None)
            if sch is None:  # short or Indigenous-name keys (VSB "Carleton", "Roberts"): word match, then location
                kw = set(norm(k).split())
                pub = [s for s in sd_schools if s["category"] == "Public School"]
                inside = [s for s in pub if it["geom"].buffer(0.0006).contains(Point(s["lon"], s["lat"]))]
                named = [s for s in pub if kw and kw <= set(norm(s["name"]).split())]
                both = [s for s in named if s in inside]
                pick = both if len(both) == 1 else named if len(named) == 1 else None
                if pick is None:
                    elem = [s for s in inside if not re.search(r"secondary|middle|annex|learning|adult|online|centre|program", s["name"], re.I)]
                    pick = elem if len(elem) == 1 else None
                if pick:
                    sch = pick[0]
                    report.append(f"- matched {k} → {sch['name']} (by {'name' if pick in (both, named) else 'location'})")
            fr = (sch or {}).get("fraser") or {}
            note = notes.get((str(sd), k))
            if sch:
                ok = it["geom"].buffer(1e-7).contains(Point(sch["lon"], sch["lat"]))
                if not ok:
                    inside_fail.append(k)
            area = to_local_m(it["geom"], lat0).area / 1e6
            props = {"key": k, "sd": sd, "quality": q,
                     "school": sch["name"] if sch else (it.get("label") or k.title()),
                     "school_id": sch["id"] if sch else None,
                     "lat": sch["lat"] if sch else None, "lon": sch["lon"] if sch else None,
                     "rank": fr.get("rank"), "rank5": fr.get("rank5"), "rating": fr.get("rating"),
                     "rating5": fr.get("rating5"), "trend": fr.get("trend"),
                     "pct": None if fr.get("pct") is None else round(fr["pct"], 3),
                     "pct5": None if fr.get("pct5") is None else round(fr["pct5"], 3),
                     "feeder": it.get("feeder"), "edited": it.get("edited"), "note": note,
                     "area_km2": round(area, 3)}
            if not sch:
                report.append(f"- ⚠ {k}: no BCGW school matched" + (f" ({note})" if note else ""))
            g = json.loads(json.dumps(mapping(it["geom"])), parse_float=lambda s: round(float(s), 6))
            feats.append({"type": "Feature", "properties": props, "geometry": g})
            if sch:
                sch["catchment"] = f"sd{sd}:{k}"
        report.append(f"- school inside own polygon: {len(items) - len(inside_fail) - sum(1 for f in feats if not f['properties']['school_id'])}"
                      f"/{sum(1 for f in feats if f['properties']['school_id'])}" + (f" ❌ {inside_fail}" if inside_fail else " ✅"))
        fc = {"type": "FeatureCollection", "properties": {"sd": sd, "quality": q}, "features": feats}
        path = BUILD / "catchments" / f"{sd}.geojson"
        dump_json(fc, path)
        report += [f"- file: {path.name} {path.stat().st_size/1024:,.0f} KB", ""]
        built[sd] = {"quality": q, "items": items}
    dump_json(schools, BUILD / "schools.json")  # now with catchment keys
    (BUILD / "catchment_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))


if __name__ == "__main__":
    main()
