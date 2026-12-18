"""Middle and secondary catchments for Metro Vancouver -> data/build/levels/{secondary,middle}.geojson
secondary: VSB shapefile (39), City of Surrey layer (36), City of Delta map layer (37), DNV elementary KML dissolved by its secondary feeder field (44),
           Richmond district map traced along its blue secondary lines (38), nearest-school areas elsewhere.
middle:    nearest-school areas for the districts that run a full middle-school model (New Westminster 40, Coquitlam 43).
Each feature: key, sd, quality (official|traced|approximate), school_id (BCGW id) where matched."""
import json, re, sys
import numpy as np
from shapely.geometry import shape, mapping, MultiPoint, Point
from shapely.ops import unary_union, voronoi_diagram
from shapely.validation import make_valid
from common import RAW, BUILD, dump_json, polys, district_geom
from match_schools import norm

SEC_RE = r"Secondary|Senior"
SCHOOLS = json.load(open(BUILD / "schools.json"))




def level_schools(sd, level):
    out = []
    for s in SCHOOLS:
        if s["sd"] != sd or s["category"] != "Public School" or s["facility"] != "Standard School":
            continue
        lv, nm = s["level"] or "", s["name"]
        # the BCGW level field is unreliable (many secondaries are tagged "Elementary"), so go by name
        if level == "secondary" and re.search(r"Secondary|Senior|Collegiate", nm) and not re.search(r"Middle|Learning|Adult|Online|Elem|Junior|Program|Alternate|Centre", nm):
            out.append(s)
        if level == "middle" and (lv == "Middle School" or re.search(r"\bMiddle\b", nm)) and not re.search(r"Secondary", nm):
            out.append(s)
    return out


def join(sd, key, geom, cands):
    kw = set(norm(key).split()) - {"secondary", "senior", "school"}
    named = [s for s in cands if kw and kw <= set(norm(s["name"]).split())]
    inside = [s for s in cands if geom.buffer(0.0005).contains(Point(s["lon"], s["lat"]))]
    both = [s for s in named if s in inside]
    for pick in (both, named, inside):
        if len(pick) == 1:
            return pick[0]
    return None


def official(sd, items, level):
    cands = level_schools(sd, level)
    feats = []
    for key, g in items:
        s = join(sd, key, g, cands)
        feats.append((sd, key, g, "official", s))
    return feats


SETTLED = shape(json.load(open(BUILD / "settled_metro.geojson"))["geometry"]).buffer(0)


def nearest(sd, level, quality="approximate", reach_m=None):
    """Nearest-school areas clipped to the district's built-up land; reach_m limits them to a radius around each
    school (for middle schools that serve only some neighbourhoods)."""
    pts = level_schools(sd, level)
    dist = district_geom(sd).intersection(SETTLED)
    if len(pts) == 1:  # one school serves the whole district (e.g. New Westminster Secondary)
        return [(sd, pts[0]["name"], dist.simplify(0.0005), "official", pts[0])]
    if len(pts) < 2:
        return []
    cells = voronoi_diagram(MultiPoint([(s["lon"], s["lat"]) for s in pts]), envelope=dist.envelope.buffer(0.5))
    out = []
    for c in cells.geoms:
        s = next((s for s in pts if c.contains(Point(s["lon"], s["lat"]))), None)
        if s:
            g = c.intersection(dist)
            if reach_m:
                g = g.intersection(Point(s["lon"], s["lat"]).buffer(reach_m / 80000))
            out.append((sd, s["name"], g.simplify(0.0005, preserve_topology=True), quality, s))
    return out


def vsb_secondary():
    import shapefile
    from pyproj import Transformer
    t = Transformer.from_crs(3857, 4326, always_xy=True)
    r = shapefile.Reader(str(RAW / "39" / "sec" / "SecondaryCatchmentBoundaries" / "Secondary"))
    groups = {}
    name_field = [f[0] for f in r.fields[1:]][0]
    for sr in r.iterShapeRecords():
        def tr(c):
            return [list(t.transform(*p[:2])) for p in c] if isinstance(c[0][0], (int, float)) else [tr(x) for x in c]
        gi = sr.shape.__geo_interface__
        groups.setdefault(sr.record[name_field], []).append(shape({"type": gi["type"], "coordinates": tr(gi["coordinates"])}))
    return [(k, polys(unary_union(v))) for k, v in groups.items()]


def surrey_secondary():
    groups = {}
    for f in json.load(open(RAW / "36" / "surrey_sec.geojson"))["features"]:
        groups.setdefault(f["properties"]["SCHOOL_NAME"].strip(), []).append(shape(f["geometry"]))
    return [(k, polys(unary_union(v))) for k, v in groups.items()]


def delta_secondary():
    groups = {}
    for f in json.load(open(RAW / "37" / "delta_secondary_catchments.geojson"))["features"]:
        groups.setdefault(f["properties"]["CATCHMENT_NAME"].strip(), []).append(make_valid(shape(f["geometry"])))
    return [(k, polys(unary_union(v))) for k, v in groups.items()]


def dnv_secondary():
    groups = {}
    for f in json.load(open(BUILD / "catchments" / "44.geojson"))["features"]:
        fd = f["properties"].get("feeder")
        if fd:
            groups.setdefault(fd, []).append(shape(f["geometry"]))
    return [(k, polys(unary_union(v).buffer(0.00002).buffer(-0.00002))) for k, v in groups.items()]


def wv_secondary():
    """West Vancouver: each secondary serves its feeder elementaries' areas, per the district's 2026/27 feeder table
    (data/raw/45/Catchment-Schools-26-27.pdf, copied to feeders_26_27.csv). Elementary -> elementary rows (Cypress Park
    -> West Bay, Eagle Harbour -> Caulfeild, Lions Bay -> Gleneagles) are followed through. Westcot feeds both
    Sentinel and West Vancouver Secondary (the School Locator lists both for every Westcot address), so its area is
    drawn into both as an option area."""
    import csv
    to = {r["elementary"]: r["receiving"].split("|") for r in csv.DictReader(open(RAW / "45" / "feeders_26_27.csv"))}
    elem = {f["properties"]["key"]: shape(f["geometry"]).buffer(0) for f in json.load(open(BUILD / "catchments" / "45.geojson"))["features"]}
    def sec_of(k, seen=()):
        out = []
        for r in to.get(k, []):
            if r.endswith("Secondary"):
                out.append(r)
            else:
                nk = next((e for e in to if e in r.upper()), None)
                if nk and nk not in seen:
                    out += sec_of(nk, seen + (k,))
        return out
    groups, opt = {}, {}
    for k, g in elem.items():
        ss = sec_of(k)
        if not ss:
            print("  SD45: no secondary for", k); continue
        for sname in ss:
            groups.setdefault(sname, []).append(g)
            if len(ss) > 1:
                opt.setdefault(sname, []).append((k.title(), [x for x in ss if x != sname]))
    cands = level_schools(45, "secondary")
    out = []
    for sname, gs in groups.items():
        note = "From the district's 2026/27 feeder-school list over the traced elementary areas."
        for ek, others in opt.get(sname, []):
            note += f" The {ek} Elementary area is an option area: families there can choose {sname} or {' or '.join(others)}."
        out.append((45, sname, polys(unary_union(gs).buffer(0.00002).buffer(-0.00002)), "traced", join(45, sname, unary_union(gs), cands), note))
    return out


def richmond_secondary():
    """Watershed on the district map's blue secondary-boundary lines, seeded at each secondary school."""
    sys.path.insert(0, str(BUILD.parent.parent / "scripts"))
    from trace_richmond import IMG, pix_of, TO_LL
    from PIL import Image
    from scipy import ndimage as ndi
    from skimage.segmentation import watershed
    import cv2
    from shapely.geometry import Polygon
    from shapely.ops import transform as stransform
    a = json.load(open(RAW / "38" / "affine.json")); M, t = np.array(a["M"]), np.array(a["t"])
    P = pix_of(M, t)
    rgb = np.asarray(Image.open(IMG).convert("RGB")).astype(np.int16)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    blue = ndi.binary_dilation((b > 150) & (r < 90) & (g < 160), iterations=2)
    elem = np.load(RAW / "38" / "labels.npz")["lab"] > 0          # area covered by the traced elementary catchments
    cost = ndi.gaussian_filter(blue.astype(float), 1.5) + 0.001
    markers = np.zeros(blue.shape, np.int32)
    sec = level_schools(38, "secondary")
    for i, s in enumerate(sec, 1):
        x, y = (int(round(v)) for v in P(s["lon"], s["lat"]))
        markers[y - 4:y + 5, x - 4:x + 5] = i
    lab = watershed(cost, markers, mask=elem)
    to_ll = lambda x, y, z=None: TO_LL.transform(*(M @ np.array([x, y]) + t))
    out = []
    for i, s in enumerate(sec, 1):
        m = (lab == i).astype(np.uint8)
        cs, hier = cv2.findContours(m, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        ps = [Polygon(c[:, 0, :] + 0.5).buffer(0) for k, c in enumerate(cs) if hier[0][k][3] == -1 and len(c) >= 4 and cv2.contourArea(c) > 400]
        if ps:
            gg = unary_union(ps).simplify(1.5)
            gg = stransform(lambda xs, ys: tuple(zip(*[to_ll(xx, yy) for xx, yy in zip(xs, ys)])), gg)
            out.append((38, s["name"], gg.buffer(0.00003, join_style=2), "traced", s))
    return out


def located(sd, level):
    """Areas drawn from the district's School Locator answers (scripts/locator_map.py + locator_blocks.py with LEVEL=level):
    lines follow streets; approximate, shown as such with its own explanation."""
    src = RAW / str(sd) / f"blocks_{level}.geojson"
    cands = level_schools(sd, level)
    extra = {"Terry Fox Secondary": " Burke Mountain addresses go to Burke Mountain Secondary for Grades 8-10, then Terry Fox for 11-12 "
                                    "(Burke Mountain is new and not yet in BC's school register)."} if sd == 43 and level == "secondary" else {}
    out = []
    for f in json.load(open(src))["features"]:
        name, g = f["properties"]["School"], shape(f["geometry"]).buffer(0)
        s = next((c for c in cands if c["name"] == name), None) or join(sd, name, g, cands)
        out.append((sd, name, polys(g), "located", s, (f["properties"].get("Note") or "") + extra.get(name, "")))
    return out


def main():
    sec = []
    sec += official(39, vsb_secondary(), "secondary")
    sec += official(36, surrey_secondary(), "secondary")
    sec += official(37, delta_secondary(), "secondary")
    sec += official(44, dnv_secondary(), "secondary")
    sec += richmond_secondary()
    sec += wv_secondary()
    # SD35, SD41, SD42: from the districts' own maps (registry/province.yaml); SD37: City of Delta layer above
    sec += nearest(40, "secondary")
    sec += located(43, "secondary")   # Coquitlam: from School Locator answers (lines follow streets)
    mid = nearest(40, "middle")
    mid += located(43, "middle")
    # Langley: middle schools serve only some neighbourhoods (the rest stay K-7); approximate, within ~2.5 km of each
    mid += [(sd, k, g, "partial", s) for sd, k, g, q, s in nearest(35, "middle", reach_m=2500)]
    for level, feats in (("secondary", sec), ("middle", mid)):
        out = []
        for sd, key, g, q, s, *note in feats:
            if g is None or g.is_empty:
                continue
            g = g.simplify(0.00003, preserve_topology=True)
            out.append({"type": "Feature", "geometry": mapping(g), "properties": {
                "key": key, "sd": sd, "quality": q, "school": s["name"] if s else key.title() + " Secondary",
                "school_id": s["id"] if s else None, "lat": s["lat"] if s else None, "lon": s["lon"] if s else None,
                "rank": (s.get("fraser") or {}).get("rank") if s else None, "pct": (s.get("fraser") or {}).get("pct") if s else None, "note": note[0] if note else None}})
        dump_json({"type": "FeatureCollection", "features": out}, BUILD / "levels" / f"{level}.geojson")
        miss = [f["properties"]["key"] for f in out if not f["properties"]["school_id"]]
        print(level, len(out), "catchments; unmatched:", miss)


if __name__ == "__main__":
    main()
