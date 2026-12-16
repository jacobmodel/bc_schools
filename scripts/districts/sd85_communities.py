"""SD85 Vancouver Island North: school attendance by community, from the district's draft map (December 2026,
data/raw/85/sd85_attendance_areas_draft_2026-12.pdf). The district draws no lines: each community goes to a named
elementary and secondary school. Each community (BC Geographical Names point) gets the land nearer to it than to any
other listed community (Voronoi), and the cells are merged by school.
Writes data/raw/85/elementary_by_community.geojson and secondary_by_community.geojson (School, Note)."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import ROOT
import json, sys
from pathlib import Path
from shapely.geometry import Point, MultiPoint, mapping
from shapely.ops import unary_union, voronoi_diagram
import province

# community: (lon, lat, elementary, secondary) -- the district's table; points from BC Geographical Names
C = {
    "Fort Rupert": (-127.41111, 50.69306, "Fort Rupert Elementary", "Port Hardy Secondary"),
    "Port Hardy": (-127.49806, 50.72444, "Eagle View Elementary", "Port Hardy Secondary"),
    "Bear Cove": (-127.4625, 50.72444, "Eagle View Elementary", "Port Hardy Secondary"),
    "Coal Harbour": (-127.5828, 50.59939, "Eagle View Elementary", "Port Hardy Secondary"),
    "Quatsino": (-127.6514, 50.5347, "Eagle View Elementary", "Port Hardy Secondary"),
    "Holberg": (-128.01313, 50.65562, "Eagle View Elementary", "Port Hardy Secondary"),
    "Winter Harbour": (-128.03126, 50.5164, "Eagle View Elementary", "Port Hardy Secondary"),
    "Port McNeill": (-127.08361, 50.58944, "Sunset Elementary", "North Island Secondary"),
    "Hyde Creek": (-127.00145, 50.58309, "Sunset Elementary", "North Island Secondary"),
    "Telegraph Cove": (-126.83028, 50.54861, "Sunset Elementary", "North Island Secondary"),
    "Woss": (-126.60521, 50.21537, "Sunset Elementary", "North Island Secondary"),
    "Sointula": (-127.01812, 50.63309, "A J Elliott Elementary", "North Island Secondary"),
    "Alert Bay": (-126.92778, 50.58389, "Alert Bay Elementary", "North Island Secondary"),
    "Port Alice": (-127.48806, 50.42667, "Sea View Elementary School", "North Island Secondary"),
}
dg = province.district_geom(85)
cells = voronoi_diagram(MultiPoint([(v[0], v[1]) for v in C.values()]), envelope=dg.envelope.buffer(0.5))
for col, fname in ((2, "elementary"), (3, "secondary")):
    by = {}
    for c in cells.geoms:
        name = next(n for n, v in C.items() if c.contains(Point(v[0], v[1])))
        by.setdefault(C[name][col], []).append((name, c.intersection(dg)))
    feats = []
    for school, parts in by.items():
        comm = sorted(n for n, _ in parts)
        feats.append({"type": "Feature", "geometry": mapping(unary_union([g for _, g in parts]).buffer(0)),
                      "properties": {"School": school, "Note": "District's draft map (December 2026): serves " + ", ".join(comm) + "."}})
        print(f"{fname:10s} {school:30s} {', '.join(comm)}")
    json.dump({"type": "FeatureCollection", "features": feats}, open(ROOT / "data/raw/85" / f"{fname}_by_community.geojson", "w"))
