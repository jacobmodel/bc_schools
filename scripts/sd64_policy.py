"""Gulf Islands (SD 64) catchments from the district's Policy 3.20 "Catchment Areas" (www.sd64.bc.ca/3-20-catchment-areas).

The policy defines catchments in words: one school per island, except Salt Spring Island, which it splits three ways
by the trunk roads a home's road "empties onto". Here:
  * islands: BC land (province.land_mask) inside the district, each island to the school on it (North and South
    Pender together);
  * Salt Spring: the trunk roads the policy names are seeded with their school (Fulford-Ganges Rd split at the Horel Rd
    junction; Lower Ganges Rd split at Central, the Vesuvius Bay Rd crossroads; Robinson Rd only as far north as Mansell Rd); every other road
    takes the school of the nearest seeded road along the road network (BC Digital Road Atlas), and the island is
    split between schools by nearest road (Voronoi of points along the roads).
Writes data/raw/64/policy_elementary.geojson and policy_secondary.geojson (property School, Note)."""
import json, sys
from collections import defaultdict
from pathlib import Path
import heapq
import numpy as np
from shapely.geometry import shape, mapping, Point, MultiPoint, LineString
from shapely.ops import unary_union, voronoi_diagram, transform
from pyproj import Transformer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import province  # noqa: E402

F = Transformer.from_crs(4326, 3005, always_xy=True).transform
B = Transformer.from_crs(3005, 4326, always_xy=True).transform
SRC = "Gulf Islands School District Policy 3.20, Catchment Areas (revised Jan. 29, 2026)"

district = unary_union([shape(f["geometry"]).buffer(0) for f in json.load(open(ROOT / "data/raw/bcgw/districts_raw.json"))["features"]
                        if int(f["properties"]["SCHOOL_DISTRICT_NUMBER"]) == 64])
land = transform(F, province.land_mask().intersection(district.buffer(0.01))).buffer(0)
islands = [g for g in getattr(land, "geoms", [land]) if g.area > 2e5]
schools = {s["name"]: s for s in json.load(open(ROOT / "data/build/schools.json")) if s["sd"] == 64}
pt = lambda n: Point(*F(schools[n]["lon"], schools[n]["lat"]))


def island_of(name, extra_m=0):
    p = pt(name)
    own = [g for g in islands if g.buffer(30).contains(p)]
    assert own, f"no island for {name}"
    g = own[0]
    if extra_m:  # North and South Pender are joined by a bridge
        g = unary_union([g] + [h for h in islands if h is not g and h.distance(g) < extra_m])
    return g


saltspring = island_of("Salt Spring Elementary")
pender = island_of("Pender Islands Elem-Secondary", extra_m=150)
galiano, mayne, saturna = island_of("Galiano Community School"), island_of("Mayne Island School"), island_of("Saturna Island Elementary Secondary")

# ---- Salt Spring: roads -> schools
roads = []
for f in json.load(open(ROOT / "data/raw/64/saltspring_roads_dra.json"))["features"]:
    nm = f["properties"].get("ROAD_NAME_FULL") or ""
    if "Ferry" in nm or f["properties"].get("ROAD_CLASS") in ("ferry", "water"):
        continue
    g = transform(F, shape(f["geometry"]))
    for l in getattr(g, "geoms", [g]):
        if l.intersects(saltspring.buffer(50)):
            roads.append((nm, l))
byname = defaultdict(list)
for nm, l in roads:
    byname[nm].append(l)


def junction(a, b):
    x = unary_union(byname[a]).intersection(unary_union(byname[b]).buffer(15))
    assert not x.is_empty, f"{a} does not meet {b}"
    return x.centroid


horel_y = junction("Fulford-Ganges Rd", "Horel Rd").y          # Fulford-Ganges Rd runs north (Ganges) - south (Fulford)
central_y = junction("Lower Ganges Rd", "Vesuvius Bay Rd").y  # "Central": the crossroads at Central Hall (Vesuvius Bay / North End Rds)
mansell_y = junction("Robinson Rd", "Mansell Rd").y
FUL, SSE, FERN = "Fulford Community Elementary", "Salt Spring Elementary", "Fernwood Elementary"


def seed(nm, l):
    y = l.centroid.y
    if nm == "Fulford-Ganges Rd":
        return FUL if y < horel_y else SSE
    if nm in ("Horel Rd", "Isabella Point Rd", "Beaver Point Rd"):
        return FUL
    if nm == "Lower Ganges Rd":
        return SSE if y < central_y else None
    if nm == "Long Harbour Rd":
        return SSE
    if nm == "Robinson Rd":
        return SSE if y <= mansell_y + 20 else None
    if nm in ("Vesuvius Bay Rd", "Sunset Dr", "North End Rd", "Walker's Hook Rd", "Upper Ganges Rd"):
        return FERN
    return None


# road graph: nodes are rounded end/vertex points, edges are road pieces weighted by length
key = lambda c: (round(c[0] / 3), round(c[1] / 3))
adj = defaultdict(list)
edges = []
for i, (nm, l) in enumerate(roads):
    cs = list(l.coords)
    for a, b in zip(cs, cs[1:]):
        ka, kb = key(a), key(b); d = float(np.hypot(b[0] - a[0], b[1] - a[1]))
        adj[ka].append((kb, d)); adj[kb].append((ka, d))
    edges.append((i, key(cs[0]), key(cs[-1])))
dist, lab, heap = {}, {}, []
for i, (nm, l) in enumerate(roads):
    s = seed(nm, l)
    if s:
        for c in l.coords:
            k = key(c)
            if dist.get(k, 1e18) > 0:
                dist[k] = 0; lab[k] = s; heapq.heappush(heap, (0.0, k))
while heap:
    d, k = heapq.heappop(heap)
    if d > dist[k]:
        continue
    for k2, w in adj[k]:
        if d + w < dist.get(k2, 1e18):
            dist[k2] = d + w; lab[k2] = lab[k]; heapq.heappush(heap, (d + w, k2))

pts = []
for nm, l in roads:
    n = max(2, int(l.length // 25))
    for t in np.linspace(0, l.length, n):
        p = l.interpolate(t)
        k = key((p.x, p.y))
        # the label of the nearest graph vertex on this road
        best = min(l.coords, key=lambda c: (c[0] - p.x) ** 2 + (c[1] - p.y) ** 2)
        s = seed(nm, l) or lab.get(key(best))
        if s:
            pts.append((p, s))
cells = voronoi_diagram(MultiPoint([p for p, _ in pts]), envelope=saltspring.envelope.buffer(2000))
from shapely import STRtree
tree = STRtree([p for p, _ in pts])
parts = defaultdict(list)
for c in cells.geoms:
    i = tree.query(c.representative_point(), predicate="intersects")
    j = int(tree.nearest(c.representative_point()))
    parts[pts[j][1]].append(c)
ss = {k: unary_union(v).intersection(saltspring).buffer(0) for k, v in parts.items()}
for k, g in ss.items():
    print(f"  Salt Spring {k}: {g.area / 1e6:.1f} km2")

NOTE_SS = (f"Salt Spring Island is split by the roads a home's road empties onto ({SRC}). Lines between roads are drawn "
           "half-way between the nearest roads, so check homes near a line with the district.")
elem = [(FUL, ss[FUL], NOTE_SS), (SSE, ss[SSE], NOTE_SS + " Salt Spring Elementary also takes Grade 6-7 French immersion students district-wide."),
        (FERN, ss[FERN], NOTE_SS),
        ("Galiano Community School", galiano, f"Kindergarten to Grade 7, Galiano Island ({SRC}). Grades 8-9 attend Pender Islands School."),
        ("Mayne Island School", mayne, f"Kindergarten to Grade 7, Mayne Island ({SRC}). Grades 8-9 attend Pender Islands School."),
        ("Saturna Island Elementary Secondary", saturna, f"Kindergarten to Grade 5, Saturna Island ({SRC}). Grades 6-9 attend Pender Islands School."),
        ("Pender Islands Elem-Secondary", pender, f"Kindergarten to Grade 12, North and South Pender Island ({SRC}).")]
sec = [("Gulf Islands Secondary", saltspring, f"Grades 8-9 for Salt Spring Island; a school of choice for Grades 10-12 district-wide, and the school for Grades 8-12 French immersion ({SRC})."),
       ("Pender Islands Elem-Secondary", unary_union([pender, mayne, galiano, saturna]),
        f"Grades 8-9 for Pender, Mayne and Galiano Islands, Grades 6-9 for Saturna Island; Grades 10-12 a school of choice district-wide ({SRC}).")]
for lv, items in (("elementary", elem), ("secondary", sec)):
    fs = [{"type": "Feature", "geometry": mapping(transform(B, g.simplify(3))), "properties": {"School": n, "Note": note}} for n, g, note in items]
    json.dump({"type": "FeatureCollection", "features": fs}, open(ROOT / f"data/raw/64/policy_{lv}.geojson", "w"))
    print(lv, len(fs), "areas")
