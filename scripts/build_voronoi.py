"""Nearest-school areas for quality:none districts → data/build/catchments/<sd>.voronoi.geojson.

Voronoi cells of public standard elementary schools, clipped to the district. Labelled in the UI as
"distance-based guide, not official catchments". Optional layer, lazy-loaded.
"""
import json, re, sys
from shapely.geometry import shape, mapping, MultiPoint, Point
from shapely.ops import voronoi_diagram, unary_union
from common import RAW, BUILD, ROOT, load_yaml, dump_json
import province


METRO_SDS = {35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45}  # districts covered by the built-up-land layer


def settled_land():
    p = BUILD / "settled_metro.geojson"
    return shape(json.load(open(p))["geometry"]).buffer(0) if p.exists() else None


def main():
    reg = {e["sd"]: e for e in load_yaml(ROOT / "registry" / "districts.yaml")}
    raw = json.load(open(RAW / "bcgw" / "districts_raw.json"))
    dgeom = {}
    for f in raw["features"]:
        sd = int(f["properties"]["SCHOOL_DISTRICT_NUMBER"])
        dgeom.setdefault(sd, []).append(shape(f["geometry"]).buffer(0))
    schools = json.loads((BUILD / "schools.json").read_text())
    n = 0
    for sd, e in reg.items():
        if e["quality"] != "none" or sd not in dgeom:
            continue
        # the same choice of schools as province.py: names, plus registry/school_levels.csv (e.g. Coquitlam's Inquiry
        # Hub is a Grade 9-12 choice school though the register files it as elementary)
        pts = [s for s in province.schools(sd, "elementary") if s.get("lat") is not None and s.get("lon") is not None]
        if len(pts) < 2:
            continue
        district = unary_union(dgeom[sd])
        settled = settled_land()
        if settled is not None and sd in METRO_SDS:
            district = district.intersection(settled)  # stop at mountains / watersheds (Metro Vancouver only)
        mp = MultiPoint([(s["lon"], s["lat"]) for s in pts])
        cells = voronoi_diagram(mp, envelope=district.envelope.buffer(0.5))
        feats = []
        for c in cells.geoms:
            s = next((s for s in pts if c.contains(Point(s["lon"], s["lat"]))), None)
            if not s:
                continue
            g = c.intersection(district).simplify(0.0008, preserve_topology=True)
            if g.is_empty:
                continue
            fr = s.get("fraser") or {}
            feats.append({"type": "Feature", "properties": {
                "key": s["id"], "sd": sd, "quality": "voronoi", "school": s["name"], "school_id": s["id"],
                "lat": s["lat"], "lon": s["lon"], "rank": fr.get("rank"), "rank5": fr.get("rank5"),
                "rating": fr.get("rating"), "rating5": fr.get("rating5"), "trend": fr.get("trend"),
                "pct": fr.get("pct"), "pct5": fr.get("pct5")},
                "geometry": json.loads(json.dumps(mapping(g)), parse_float=lambda v: round(float(v), 5))})
        dump_json({"type": "FeatureCollection", "properties": {"sd": sd, "quality": "voronoi"}, "features": feats},
                  BUILD / "catchments" / f"{sd}.voronoi.geojson")
        n += 1
    print(f"voronoi layers: {n}", file=sys.stderr)


if __name__ == "__main__":
    main()
