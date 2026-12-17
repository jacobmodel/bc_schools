"""SD48 Sea to Sky: catchments from the district's own sources (sent by the district, December 2026):
  - its Google My Maps "Squamish Catchment Boundaries" (data/raw/48/squamish_catchments.kml: KML export of
    mid=1r0ITy_wa24VYh1d4eNcDg9KnVky-6Lc, downloaded 2026-12-17): five Squamish elementary areas and two Squamish
    French immersion areas;
  - Policy 501 (Student Registration, Enrolment and Placement), Appendix 1 (data/raw/48/policy501.txt): the board's
    written catchment descriptions for Squamish, Whistler and Pemberton.
Town areas (Policy 501): Whistler is "Former Garibaldi town site north to Soo River". Drawn with BC Freshwater Atlas
named watersheds (data/raw/48/fwa_named_watersheds.geojson, WFS WHSE_BASEMAPPING.FWA_NAMED_WATERSHEDS_POLY):
  Whistler  = the Cheakamus River watershed north of the Garibaldi townsite (BC Geographical Names point) plus the
              Green River watershed above the Soo River's mouth, and the Soo River's own watershed south of the river;
  Pemberton = the Lillooet River, Seton River and Cayoosh Creek watersheds (Pemberton, Mount Currie, Birken, D'Arcy),
              less Whistler;
  Squamish  = the rest of the district (Squamish River and Howe Sound, Furry Creek to Upper Squamish).
Within the towns:
  Squamish elementary: the district's map polygons (overlaps of a few metres go to the nearer school); the map's holes
    and enclosed slivers join the map area they border most; the open land of the Squamish area the map leaves out
    (Furry Creek to Upper Squamish and Cheakamus, mountains) goes to the nearest of the four schools on the map's edge
    (approximate, said in the note).
  Whistler elementary: Policy 501's rules, split by Highway 99 (Digital Road Atlas), Alta Lake and Alta Creek (the
    River of Golden Dreams, FWA) and by the streets the policy names: on the west side Blueberry (Blueberry Dr and its
    side streets) and north -> Myrtle Philip, Westside Road (Alta Lake Rd, west of the lake and creek) and south of
    Blueberry -> Spring Creek; on the east side north of Spruce Grove (its streets) -> Myrtle Philip, Spruce Grove
    and south -> Spring Creek. Each road segment is labelled by those rules; land goes to the label of the nearest
    road on its side of the highway (and of the lake/creek); outside the Whistler roads region (Function Junction south
    to Garibaldi, north to the Soo River, the mountains) to the label of the nearest labelled road.
  Pemberton elementary: Policy 501 gives Blackwater Creek (K-3) "students living north of White Creek"; no White Creek
    is in BC Geographical Names or the Freshwater Atlas, so the split is by nearest school (approximate).
Writes data/raw/48/{elementary,middle,secondary,traced_french}.geojson (School, Quality, Note)."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
import json, warnings
warnings.filterwarnings("ignore", category=DeprecationWarning)
import shapely
from shapely import STRtree
import xml.etree.ElementTree as ET
from shapely.geometry import shape, mapping, Point, Polygon, LineString, MultiPoint, box
from shapely.ops import unary_union, transform, voronoi_diagram, nearest_points, linemerge
from common import proj, RAW, road_features, district_geom, polys
import province

T, B = proj(4326, 26910), proj(26910, 4326)
D = RAW / "48"
tm = lambda g: transform(T, shapely.force_2d(g))
parts = lambda g: [] if g is None or g.is_empty else list(getattr(g, "geoms", [g]))
pt = lambda lon, lat: tm(Point(lon, lat))

# ---- schools (register names and locations) --------------------------------------------------------------------
S = {s["name"]: s for lv in ("elementary", "middle", "secondary") for s in province.schools(48, lv)}
SP = {n: pt(s["lon"], s["lat"]) for n, s in S.items()}
BRE, GHE, MQE, SQE, VCE = ("Brackendale Elementary", "Garibaldi Highlands Elementary", "Mamquam Elementary",
                           "Ecole Squamish Elementary", "Valleycliffe Elementary")
MPE, SCE, SHE, BCE = "Myrtle Philip Community School", "Spring Creek Community School", "Signal Hill Elementary", "Blackwater Creek Elementary"
DRM, HSS, WSS, PSS = "Don Ross Middle School", "Howe Sound Secondary", "Whistler Secondary", "Pemberton Secondary"
for n in (BRE, GHE, MQE, SQE, VCE, MPE, SCE, SHE, BCE, DRM, HSS, WSS, PSS):
    assert n in S, f"not in the school register: {n}"

district = tm(district_geom(48))

# ---- the district's map (KML) ------------------------------------------------------------------------------------
K = "{http://www.opengis.net/kml/2.2}"
kml = {}
for fo in ET.parse(D / "squamish_catchments.kml").getroot().iter(K + "Folder"):
    for pm in fo.findall(K + "Placemark"):
        for pg in pm.iter(K + "Polygon"):
            ring = [tuple(map(float, c.split(",")[:2])) for c in pg.find(f".//{K}outerBoundaryIs//{K}coordinates").text.split()]
            kml.setdefault(pm.find(K + "name").text.strip(), []).append(tm(Polygon(ring)).buffer(0))
kml = {k: unary_union(v) for k, v in kml.items()}
MAP_EL = {BRE: kml["BRE Catchment"], VCE: kml["VCE Catchment"], SQE: kml["SQE Catchment"], MQE: kml["MQE Catchment"], GHE: kml["GHE Catchment"]}
MAP_FI = {GHE: kml["GHE French Immersion Catchment"], SQE: kml["SQE French Immersion Catchment"]}


def disjoint(areas):
    """Map polygons overlap by a few metres along shared edges: each overlap goes to the nearer school."""
    out = dict(areas)
    names = list(out)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            o = out[a].intersection(out[b])
            if o.area < 1:
                continue
            c = o.representative_point()
            lose = b if SP[a].distance(c) <= SP[b].distance(c) else a
            out[lose] = out[lose].difference(o)
    return out


def nearest_split(area, names):
    """area split among schools `names` by nearest school."""
    cells = voronoi_diagram(MultiPoint([SP[n] for n in names]), envelope=area.envelope.buffer(50000))
    out = {}
    for c in cells.geoms:
        n = next(n for n in names if c.contains(SP[n]))
        out[n] = c.intersection(area)
    return out


# ---- town areas from FWA named watersheds ----------------------------------------------------------------------------
ws = {}
for f in json.load(open(D / "fwa_named_watersheds.geojson"))["features"]:
    ws.setdefault(f["properties"]["GNIS_NAME"], []).append(tm(shape(f["geometry"])).buffer(0))
ws = {k: unary_union(v) for k, v in ws.items()}
streams = json.load(open(D / "fwa_streams.geojson"))["features"]
river = lambda n: linemerge(unary_union([tm(shape(f["geometry"])) for f in streams if f["properties"]["GNIS_NAME"] == n]))
soo, green = river("Soo River"), river("Green River")
soo_mouth = nearest_points(soo, green)[0]
garibaldi = pt(-123.15131285, 49.9664684)      # BC Geographical Names: Garibaldi (locality), the former townsite
BIG = 200000
north_of = lambda y: box(-BIG * 10, y, BIG * 10, 1e8)
# the Soo River's watershed south of the river: cut it by the river (run on from its source to the watershed's edge)
src_end = max((Point(c) for l in parts(soo) for c in (l.coords[0], l.coords[-1])), key=lambda p: p.distance(soo_mouth))
w_soo = ws["Soo River"]
edge = nearest_points(w_soo.boundary, src_end)[0]
cut = unary_union([soo, LineString([src_end, edge]), LineString([soo_mouth, nearest_points(w_soo.boundary, soo_mouth)[0]])]).buffer(3)
halves = sorted(parts(w_soo.difference(cut)), key=lambda p: -p.area)[:2]
soo_south = min(halves, key=lambda p: p.centroid.y)
print(f"Soo River watershed: {w_soo.area / 1e6:.0f} km2, cut into {[round(p.area / 1e6) for p in halves]} km2 (south half to Whistler)")
whistler = unary_union([ws["Cheakamus River"].intersection(north_of(garibaldi.y)),
                        ws["Green River"].difference(north_of(soo_mouth.y)).difference(w_soo), soo_south]).intersection(district)
pemberton = unary_union([ws["Lillooet River"], ws["Seton River"], ws["Cayoosh Creek"]]).intersection(district).difference(whistler)
squamish = district.difference(whistler).difference(pemberton)
towns = {"w": whistler.buffer(0), "p": pemberton.buffer(0), "s": squamish.buffer(0)}
# watershed edges and the district's edge differ by metres: pieces under 1 km2 join the town they share most border with
for k in list(towns):
    keep, small = [], []
    for q in parts(towns[k]):
        (keep if q.area >= 1e6 else small).append(q)
    towns[k] = unary_union(keep)
    for q in small:
        best = max((j for j in towns if j != k), key=lambda j: towns[j].buffer(2).intersection(q.exterior).length)
        towns[best] = unary_union([towns[best], q])
whistler, pemberton, squamish = [polys(towns[k].buffer(0)) for k in ("w", "p", "s")]
for n, g, inside in (("Squamish", squamish, (BRE, GHE, MQE, SQE, VCE, DRM, HSS)), ("Whistler", whistler, (MPE, SCE, WSS)),
                     ("Pemberton", pemberton, (SHE, BCE, PSS))):
    print(f"{n:10s} {g.area / 1e6:8.0f} km2  schools inside: {all(g.contains(SP[s]) for s in inside)}")
    assert all(g.contains(SP[s]) for s in inside), n

# ---- Squamish elementary: the map, then the rest of the Squamish area by nearest school -------------------------------
SQ = [BRE, GHE, MQE, SQE, VCE]
el_map = disjoint(MAP_EL)
mapped = unary_union(list(el_map.values()))
# the map's own holes and slivers join the map area they share the longest border with; the open land around the map
# is split by nearest school among the schools on the map's edge (Mamquam is enclosed by the others on the map)
rest = {n: [] for n in SQ}
outer = []
for p in parts(squamish.difference(mapped)):
    border = {n: el_map[n].buffer(5).intersection(p.exterior).length for n in SQ}
    if p.area < 5e6 and max(border.values()) > 0:
        rest[max(border, key=border.get)].append(p)
    else:
        outer.append(p)
for n, g in nearest_split(unary_union(outer), [BRE, GHE, SQE, VCE]).items():
    rest[n].append(g)
rest = {n: unary_union(v) for n, v in rest.items()}
# a nearest-school piece cut off from its own school's map area (west of Mamquam, across the river) joins the map area
# it shares the longest border with
for n in SQ:
    for q in parts(rest[n]):
        if q.area < 5e6 and el_map[n].buffer(5).intersection(q).area == 0:
            border = {m: el_map[m].buffer(5).intersection(q.exterior).length for m in SQ if m != n}
            m = max(border, key=border.get)
            if border[m] > 0:
                rest[n] = rest[n].difference(q.buffer(0.01)); rest[m] = unary_union([rest[m], q])
sq_el = {n: polys(unary_union([el_map[n], rest[n]]).intersection(squamish)) for n in SQ}

# ---- Whistler elementary: Policy 501's rules ------------------------------------------------------------------------
WIN = (-123.072, 50.036, -122.91, 50.201)          # the Whistler basemap region (roads cover it)
roads = [f for f in road_features(["sd48-2"]) if f["geom"] is not None]
hwy = [l for f in roads if (f["properties"].get("ROAD_NAME_FULL") or "") == "Hwy 99" for l in parts(tm(f["geom"]))]
win = tm(box(*WIN))
# Highway 99 as one barrier across the window: its pieces joined to each other (nearest point to nearest point), and
# its westernmost and easternmost ends run straight on to the window's edge
hp = [unary_union(hwy)]
hp = parts(linemerge(hp[0]))
while len(hp) > 1:
    a = hp.pop(0); b = min(hp, key=a.distance); hp.remove(b)
    hp.append(unary_union([a, b, LineString(nearest_points(a, b))]))
ends = [Point(c) for l in parts(hp[0]) for c in (l.coords[0], l.coords[-1])]
ext = [LineString([e, nearest_points(win.exterior, e)[0]]) for e in (min(ends, key=lambda p: p.x), max(ends, key=lambda p: p.x))]
hwy_cut = unary_union([hp[0]] + ext).buffer(4)
lakes = {f["properties"].get("GNIS_NAME_1"): tm(shape(f["geometry"])).buffer(0)
         for f in json.load(open(RAW / "basemap/sd48-2/lakes.json"))["features"] if f["properties"].get("GNIS_NAME_1")}
w_land = whistler.intersection(win)
# Alta Lake, Alta Creek (the River of Golden Dreams) and Green Lake, closed to the highway at both ends (south of Alta
# Lake everything is south of Blueberry anyway), part the west side into Westside Road's side and the strip by the highway
_al = lakes["Alta Lake"]
_tip = min((Point(c) for c in _al.exterior.coords), key=lambda p: p.y)
_cr = river("Alta Creek")   # the FWA line starts about 400 m below the basemap lake outline: join it to the lake
alta = unary_union([_al, _cr.buffer(4), LineString(nearest_points(_al, _cr)).buffer(4), lakes["Green Lake"],
                    LineString(nearest_points(_tip, hp[0])).buffer(4), LineString(nearest_points(lakes["Green Lake"], hp[0])).buffer(4)])
sides = parts(w_land.difference(hwy_cut))
# the side holding Myrtle Philip is west of the highway, the side holding Spring Creek east of it; slivers (between the
# highway's ends and the edge of the Whistler area) join the side they share the longest border with
west = next(p for p in sides if p.contains(SP[MPE]))
east = next(p for p in sides if p.contains(SP[SCE]))
assert west is not east
for p in sides:
    if p is west or p is east:
        continue
    if p.buffer(10).intersection(west).area >= p.buffer(10).intersection(east).area:
        west = unary_union([west, p])
    else:
        east = unary_union([east, p])
BLUEBERRY = {"Blueberry Dr", "Beaver Lane", "Falcon Cres", "Heron Pl", "Peak Dr", "Ptarmigan Pl", "St. Anton Way", "St. Moritz Cres"}
SOUTH_OF_BLUEBERRY = {"Alta Vista Rd", "Alpine Cres", "Hillcrest Dr", "Hillcrest Lane", "Lakeside Rd", "Brio Entrance", "Arbutus Dr",
                      "Archibald Way", "Carleton Way"}   # Alta Vista and Brio, reached from Alta Vista Rd / the highway
SPRUCE = {"Spruce Grove Way", "Spruce Grove Cir", "Spruce Grove Lane"}
blue_s = min(tm(f["geom"]).bounds[1] for f in roads if f["properties"].get("ROAD_NAME_FULL") == "Blueberry Dr")
spruce_n = max(tm(f["geom"]).bounds[3] for f in roads if f["properties"].get("ROAD_NAME_FULL") in SPRUCE)
alta_end = max(tm(f["geom"]).bounds[3] for f in roads if f["properties"].get("ROAD_NAME_FULL") == "Alta Lake Rd")
# west of Alta Lake / Alta Creek (Westside Road's side) vs between the lake and the highway
west_lake = [p for p in parts(west.difference(alta.buffer(2))) if p.area > 1000]
band = next(p for p in west_lake if p.contains(SP[MPE]))          # Myrtle Philip sits between the lake/creek and the highway
westside = west.difference(band)


def label(name, g, zone):
    y = g.centroid.y
    if zone == "westside":   # Westside Road (Alta Lake Rd) and its side: Spring Creek up to the road's north end
        return SCE if y <= alta_end else MPE
    if zone == "band":       # between Alta Lake / Alta Creek and the highway: Blueberry and north -> Myrtle Philip
        if name in BLUEBERRY: return MPE
        if name in SOUTH_OF_BLUEBERRY: return SCE
        return MPE if y >= blue_s else SCE
    if name in SPRUCE: return SCE                  # east side: Spruce Grove and south -> Spring Creek
    return MPE if y > spruce_n else SCE


wh_el = {MPE: [], SCE: []}
all_pts = []
for zone, area in (("westside", westside), ("band", band), ("east", east)):
    pts = []
    for f in roads:
        if f["properties"]["ROAD_CLASS"] in ("trail", "recreation", "water", "resource") or "Hwy 99" in (f["properties"].get("ROAD_NAME_FULL") or ""):
            continue
        g = tm(f["geom"]).intersection(area)
        if g.is_empty:
            continue
        lab = label(f["properties"].get("ROAD_NAME_FULL") or "", tm(f["geom"]), zone)
        for l in parts(g):
            if l.length == 0: continue
            n = max(2, int(l.length // 40))
            pts += [(l.interpolate(i / n, normalized=True), lab) for i in range(n + 1)]
    all_pts += pts
    labs = {lab for _, lab in pts}
    if len(labs) == 1:
        wh_el[labs.pop()].append(area); continue
    vor = voronoi_diagram(MultiPoint([p for p, _ in pts]), envelope=area.envelope.buffer(5000))
    st = STRtree([p for p, _ in pts])
    acc = {MPE: [], SCE: []}
    for c in vor.geoms:   # each cell holds one road point: it takes that point's label
        i = st.query(c, predicate="contains")
        if len(i):
            acc[pts[i[0]][1]].append(c)
    for lab, cs in acc.items():
        if cs:
            wh_el[lab].append(unary_union(cs).intersection(area))
# outside the window (mountains, the Callaghan valley, Function Junction south to Garibaldi, north to the Soo River):
# the label of the nearest labelled street, either side of the highway
outside = whistler.difference(win)
_st = STRtree([p for p, _ in all_pts])
for c in voronoi_diagram(MultiPoint([p for p, _ in all_pts]), envelope=whistler.envelope.buffer(5000)).geoms:
    i = _st.query(c, predicate="contains")
    if len(i):
        g = c.intersection(outside)
        if not g.is_empty:
            wh_el[all_pts[i[0]][1]].append(g)
wh_el = {k: unary_union(v) for k, v in wh_el.items()}
# what the cuts left out (the highway strip, the lakes): nearest of the two areas
gap = whistler.difference(unary_union(list(wh_el.values())))
for p in parts(gap):
    k = max(wh_el, key=lambda k: wh_el[k].buffer(20).intersection(p.buffer(1)).area)
    wh_el[k] = unary_union([wh_el[k], p])
wh_el = {k: polys(v.buffer(0).intersection(whistler)) for k, v in wh_el.items()}

# ---- Pemberton elementary: nearest school (White Creek cannot be located) --------------------------------------------
pe_el = nearest_split(pemberton, [SHE, BCE])

# ---- French immersion -------------------------------------------------------------------------------------------------
fi_map = disjoint(MAP_FI)
fi_mapped = unary_union(list(fi_map.values()))
# Squamish land outside both map areas: Policy 501 by English catchment (Brackendale and Garibaldi Highlands -> GHE;
# Valleycliffe and Squamish Elementary -> SQE; Mamquam by side of Highway 99, here nearest of the two immersion schools)
fi_rest = {GHE: [], SQE: []}
for n, g in sq_el.items():
    r = g.difference(fi_mapped)
    if r.is_empty: continue
    if n in (BRE, GHE): fi_rest[GHE].append(r)
    elif n in (SQE, VCE): fi_rest[SQE].append(r)
    else:
        for k, v in nearest_split(r, [GHE, SQE]).items(): fi_rest[k].append(v)
fi = {GHE: unary_union([fi_map[GHE]] + fi_rest[GHE]).intersection(squamish), SQE: unary_union([fi_map[SQE]] + fi_rest[SQE]).intersection(squamish),
      SCE: whistler, SHE: pemberton}

# ---- notes --------------------------------------------------------------------------------------------------------
MAPSRC = "From Sea to Sky School District's Squamish catchment map (Google My Maps, sent by the district, December 2026)"
P501 = "Sea to Sky School District Policy 501, Appendix 1"
OUT_SQ = ("Land the map leaves out (Upper Squamish and the Cheakamus area to the north, which Policy 501 gives to Brackendale; "
          "the mountains) is shown by nearest school, approximate.")
NOTES_EL = {
    BRE: f"{MAPSRC}; Kindergarten to Grade 6, then Don Ross Middle (7-9) and Howe Sound Secondary (10-12). Policy 501: west of Highway 99 north of Lesky's railway crossing; east of Highway 99 north of Executive Suites, including Skyridge; the Upper Squamish and Cheakamus areas. {OUT_SQ}",
    GHE: f"{MAPSRC}; Kindergarten to Grade 6. Policy 501: from Skyline and Braemar up the hill, all of Garibaldi Highlands; east of Mashiter Creek including Ring Creek and Quest University. {OUT_SQ}",
    MQE: f"{MAPSRC}; Kindergarten to Grade 6. Policy 501: east of Highway 99 from north of Finch Drive (Garibaldi Estates) to Executive Suites, Mamquam Road to Mashiter Creek, Skyline Drive to Braemar; west of Highway 99 from north of Pioneer Street to Lesky's Crossing. {OUT_SQ}",
    SQE: f"{MAPSRC}; Kindergarten to Grade 6. Policy 501: Furry Creek, Britannia Beach, Klahanie, downtown Squamish north to Pioneer Street and south to the Mamquam Blind Channel bridge, including the Stawamus Reserve. {OUT_SQ}",
    VCE: f"{MAPSRC}; Kindergarten to Grade 6. Policy 501: Valleycliffe, Hospital Hill and the Smoke Bluffs. {OUT_SQ}",
    MPE: (f"Drawn from the district's written rule ({P501}); lines are placed by Highway 99, Alta Lake and the streets named, not by a district map. "
          "Kindergarten to Grade 7. Rule: on the west side of Highway 99, students from Blueberry and north (Westside Road goes to Spring Creek); "
          "on the east side, students living north of Spruce Grove."),
    SCE: (f"Drawn from the district's written rule ({P501}); lines are placed by Highway 99, Alta Lake and the streets named, not by a district map. "
          "Kindergarten to Grade 7. Rule: on the west side of Highway 99, Westside Road (Alta Lake Road) plus students living south of Blueberry; "
          "on the east side of Highway 99, from Spruce Grove south (to the former Garibaldi townsite)."),
    SHE: (f"Approximate (nearest school). {P501}: Signal Hill (Kindergarten to Grade 7) serves Pemberton, Mount Currie, Birken and D'Arcy; "
          "Blackwater Creek (Kindergarten to Grade 3) takes students living north of White Creek, so Grades 4 to 7 there also attend Signal Hill. "
          "White Creek is not in BC's place names or Freshwater Atlas, so the line between the two is not drawn from the rule; confirm with the district."),
    BCE: (f"Approximate (nearest school). {P501}: Kindergarten to Grade 3 for students living north of White Creek; Grades 4 to 7 attend Signal Hill Elementary. "
          "White Creek is not in BC's place names or Freshwater Atlas, so this area is only where Blackwater Creek is the nearer school; confirm with the district."),
}
TOWNS = ("Town areas: Whistler runs from the former Garibaldi townsite north to the Soo River (Policy 501); away from Highway 99 "
         "the lines between Squamish, Whistler and Pemberton follow watershed divides (BC Freshwater Atlas) and are approximate.")
el_feats = [(n, g, "official", NOTES_EL[n]) for n, g in sq_el.items()] + [(n, g, "traced", NOTES_EL[n]) for n, g in wh_el.items()] + \
           [(n, g, "approximate", NOTES_EL[n]) for n, g in pe_el.items()]
mid_feats = [(DRM, squamish, "traced", f"{P501}: Don Ross Middle (Grades 7-9, also French immersion) serves the Squamish area. In Whistler and Pemberton students stay at their elementary to Grade 7. {TOWNS}")]
sec_feats = [(HSS, squamish, "traced", f"{P501}: Howe Sound Secondary (Grades 10-12, also French immersion) serves the Squamish area; Grades 7-9 attend Don Ross Middle. {TOWNS}"),
             (WSS, whistler, "traced", f"{P501}: Whistler Secondary (Grades 8-12, also French immersion) serves all of Whistler, from the former Garibaldi townsite north to the Soo River. {TOWNS}"),
             (PSS, pemberton, "traced", f"{P501}: Pemberton Secondary (Grades 8-12, also French immersion) serves Pemberton, Mount Currie, Birken and D'Arcy. {TOWNS}")]
FI_SQ = (f"{MAPSRC.replace('catchment map', 'French immersion catchment map')}; Kindergarten to Grade 6, then Don Ross Middle and Howe Sound Secondary. "
         "Policy 501: Garibaldi Highlands immersion takes the Brackendale and Garibaldi Highlands catchments and Mamquam east of Highway 99; "
         "Squamish Elementary immersion takes the Valleycliffe and Squamish Elementary catchments and Mamquam west of Highway 99. ")
fi_feats = [(GHE, fi[GHE], "official", FI_SQ + "Land outside the map follows those rules by English catchment (approximate)."),
            (SQE, fi[SQE], "official", FI_SQ + "The map puts the Mamquam Road and Powerhouse Springs Road area east of Mashiter Creek (Garibaldi Highlands' "
             "English catchment) in Squamish Elementary's immersion area, where Policy 501 would give Garibaldi Highlands; check with the district."),
            (SCE, fi[SCE], "traced", f"{P501}: French immersion (Grades 5-7) at Spring Creek for all of Whistler (former Garibaldi townsite north to the Soo River); continues at Whistler Secondary. {TOWNS}"),
            (SHE, fi[SHE], "traced", f"{P501}: French immersion (Grades 5-7) at Signal Hill for Pemberton, Mount Currie, Birken and D'Arcy; continues at Pemberton Secondary. {TOWNS}")]


def write(name, feats):
    fc = []
    for n, g, q, note in feats:
        g = polys(g.buffer(0))
        if not g.buffer(1).contains(SP[n]) and q != "approximate": print(f"  WARNING {name}: {n} is outside its own area")
        print(f"  {name:14s} {n:34s} {g.area / 1e6:8.1f} km2  {q:11s} school inside: {g.buffer(1).contains(SP[n])}")
        fc.append({"type": "Feature", "geometry": json.loads(json.dumps(mapping(transform(B, g))), parse_float=lambda v: round(float(v), 7)),
                   "properties": {"School": n, "Quality": q, "Note": note}})
    json.dump({"type": "FeatureCollection", "features": fc}, open(D / f"{name}.geojson", "w"), ensure_ascii=False, separators=(",", ":"))


write("elementary", el_feats)
write("middle", mid_feats)
write("secondary", sec_feats)
write("traced_french", fi_feats)
