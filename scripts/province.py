"""Catchments outside Metro Vancouver, district by district, from the best source available:
  1. published GIS (district or city open data / ArcGIS)          -> quality "official"
  2. a district PDF map traced to lines                             -> quality "traced"
  3. nearest-school areas clipped to built-up land                  -> quality "approximate"
Config: registry/province.yaml (one entry per district). Writes, per district:
  data/build/catchments/<sd>.prov.geojson     elementary
  data/build/levels/middle.<sd>.geojson       middle (districts that run middle schools)
  data/build/levels/secondary.<sd>.geojson    secondary
Usage: python3 scripts/province.py 33 34 75"""
import json, re, sys
from shapely.geometry import shape, mapping, MultiPoint, Point, Polygon, MultiPolygon, box
from shapely.ops import unary_union, voronoi_diagram, polygonize
from shapely.validation import make_valid
from common import RAW, BUILD, ROOT, load_yaml, dump_json, valid, polys, district_geom  # noqa: F401 (re-exported: province.district_geom)

DEG = 1 / 111000
SCHOOLS = json.load(open(BUILD / "schools.json"))
# choice / program schools have no catchment of their own
CHOICE = r"Traditional|Fundamental|Montessori|Fine Arts|Integrated Arts|of the Arts|Science & Technology|ASIA\b|Academy|Online|Learning Cent|Alternat|Distance|Program|Outreach|Virtual|Home ?School|Adult|Continuing|Storefront|Youth|Connect|Achieve|eSchool|e-School"


def settled():
    gs = [shape(json.load(open(p))["geometry"]).buffer(0) for p in BUILD.glob("settled_*.geojson")]
    return unary_union(gs) if gs else None


import csv as _csv
import unicodedata as _ud
_nfc = lambda t: _ud.normalize("NFC", t)
LEVEL_OVERRIDE = {(int(r["sd"]), _nfc(r["school"])): set(r["level"].split("+")) for r in _csv.DictReader(open(ROOT / "registry" / "school_levels.csv", encoding="utf-8"))}


def schools(sd, level):
    """Public standard schools of one kind, by name (the BCGW level field is unreliable);
    registry/school_levels.csv fixes names that mislead (a Grade 8-12 "Community School")."""
    if level == "french":
        return french_schools(sd)
    out = []
    for s in SCHOOLS:
        if s["sd"] != sd or s["category"] != "Public School" or s["facility"] != "Standard School" or s["francophone"]:
            continue
        nm = s["name"]
        ov = LEVEL_OVERRIDE.get((sd, _nfc(nm)))  # checked first: a K-9 "Traditional" school can be a neighbourhood school
        if ov:
            if level in ov:
                out.append(s)
            continue
        if re.search(CHOICE, nm):
            continue
        # "Junior" schools outside Metro are junior secondaries (Grades 8-9/8-10), not middle schools
        sec = bool(re.search(r"Secondary|Senior|Collegiate|\bHigh\b|\bJunior\b", nm)) and not re.search(r"Middle|Elem", nm)
        mid = bool(re.search(r"\bMiddle\b", nm)) and not re.search(r"Secondary", nm)
        both = bool(re.search(r"Elem\w*[ -]+(Jr[ .-]*|Junior )?Sec|K-12", nm)) or (
            (s.get("level") or "") == "Elementary-Secondary" and not re.search(r"Elementary|Secondary|Middle|Junior|Senior", nm))
        # combined K-12 schools serve both levels (by name, or by the registry's level for generic names like "Atlin School")
        if level == "secondary" and (sec or both) or level == "middle" and mid or level == "elementary" and (not sec and not mid or both):
            out.append(s)
    return out


def lines_to_areas(sd, path, level, gap_m=5, quality=None, base_note=None, extra=None):
    """Boundary lines only (no names): cut the district by the lines, name each piece by the school inside it,
    and merge school-less pieces into the neighbour they share the longest border with."""
    dg = district_geom(sd)
    ls = [shape(f["geometry"]) for f in json.load(open(path))["features"] if f["properties"].get("TYPE", "B") == "B"]
    cut = dg.difference(unary_union(ls).buffer(gap_m * DEG))
    pieces = [p.buffer(gap_m * DEG * 1.05) .intersection(dg) for p in getattr(cut, "geoms", [cut]) if p.area > (60 * DEG) ** 2]
    sch = schools(sd, level) + [x for x in SCHOOLS if x["sd"] == sd and x["name"] in (extra or []) and x["category"] == "Public School"]
    named, empty, split = {}, [], set()
    for p in pieces:
        inn = [s for s in sch if p.buffer(10 * DEG).contains(Point(s["lon"], s["lat"]))]
        if len(inn) == 1:
            s = inn[0]
            named[s["id"]] = (unary_union([named[s["id"]][0], p]) if s["id"] in named else p, s)
        elif len(inn) > 1:  # schools opened since the map was drawn share a piece: split it by nearest school
            cells = voronoi_diagram(MultiPoint([(s["lon"], s["lat"]) for s in inn]), envelope=p.envelope.buffer(0.1))
            for c in cells.geoms:
                s = next((s for s in inn if c.contains(Point(s["lon"], s["lat"]))), None)
                q = polys(c.intersection(p))
                if s and q is not None and not q.is_empty:
                    named[s["id"]] = (unary_union([named[s["id"]][0], q]) if s["id"] in named else q, s)
                    split.add(s["id"])
        else:
            empty.append(p)  # no school: assigned to a neighbour below
    merged = 0
    for p in sorted(empty, key=lambda p: -p.area):
        best = max(named.items(), key=lambda kv: kv[1][0].buffer(20 * DEG).intersection(p.boundary).length, default=None)
        if best and best[1][0].buffer(20 * DEG).intersects(p):
            named[best[0]] = (unary_union([best[1][0], p]), best[1][1])
            merged += 1
    missing = [s["name"] for s in sch if s["id"] not in named]
    print(f"  SD{sd} {level}: {len(named)} areas from {len(pieces)} pieces; {merged} school-less pieces merged; no area: {missing}")
    note = "Small areas without a school are joined to their neighbour." if merged else None
    q = quality or "official"
    return [(s, polys(g), q, (base_note + " " if base_note else "") + ("Shares its mapped area with a newer school; split by nearest school. " if s["id"] in split else "") + (note or "") or None)
            for g, s in named.values()]


def arcgis_polygons(sd, path, level, name_field, quality="official", note=None):
    """Named polygons (e.g. an ArcGIS layer with a school-name field): join to schools by name, then by location."""
    from match_schools import norm
    # named polygons: match against every neighbourhood school in the district (names like "Esquimalt High" or
    # "Spectrum Community School" defeat level-by-name rules)
    sch = [s for s in SCHOOLS if s["sd"] == sd and s["category"] == "Public School" and s["facility"] == "Standard School"
           and not s["francophone"]]  # choice schools too: an official map that draws one a catchment is the authority
    out = []
    for f in json.load(open(path))["features"]:
        g = polys(shape(f["geometry"]))
        if g is None:
            continue
        nm = str(f["properties"].get(name_field) or "")
        if re.search(r"\bSD\d+|_lbl$", nm):
            continue  # neighbouring districts drawn for context
        base = re.sub(r"\(.*?\)", "", nm)
        full = set(norm(base).split()) - {"school", "ecole"}
        kw = full - {"elementary", "middle", "secondary", "community", "elem", "sec", "high", "senior", "junior"}
        inside = [s for s in sch if g.buffer(0.0005).contains(Point(s["lon"], s["lat"]))]
        pick = None
        for words in (full, kw):  # the level word first ("Springvalley Middle" vs "Springvalley Elementary")
            named = [s for s in sch if words and words <= set(norm(s["name"]).split())]
            exact = [s for s in named if set(norm(s["name"]).split()) - {"school", "ecole"} == words]
            pick = next((p for p in (exact, [s for s in named if s in inside], named) if len(p) == 1), None)
            if pick:
                break
        pick = pick or (inside if len(inside) == 1 else None)
        if pick:
            # a per-feature Quality (a map that is the district's own in one town, drawn from written rules in another)
            out.append((pick[0], g, f["properties"].get("Quality") or quality, " ".join(x for x in (note, f["properties"].get("Note")) if x) or None))
        else:
            print(f"  SD{sd} {level}: unmatched polygon '{nm}'")
    return out


def nearest(sd, level, land, pairs=(), sch=None, only_note="The only school of this kind in the district."):
    """Nearest-school areas inside the district's built-up land. pairs: [[A, B]] schools sharing one catchment
    (e.g. a K-3 primary and a 4-7 intermediate): B is left out of the split and gets A's area."""
    sch = schools(sd, level) if sch is None else sch
    twins = {b: a for a, b in pairs}
    sch_all = sch
    sch = [s for s in sch if s["name"] not in twins]
    dg = district_geom(sd)
    dist = dg
    if land is not None:
        # built-up land only where the basemap regions cover the whole district: clipping inside a town's box but not
        # around it left box-shaped holes with road-shaped strips in rural approximate areas (Dease Lake, Salmo, ...)
        boxes = unary_union([box(*r["bbox"]) for r in load_yaml(ROOT / "registry" / "regions.yaml")])
        if dg.difference(boxes).area < 0.01 * dg.area:
            dist = dg.intersection(land)
        else:
            dist = polys(dg.intersection(land_mask())) or dg  # but never over the sea (Howe Sound, inlets)
    if len(sch) == 1:
        return [(sch[0], dist, "approximate", only_note)]
    if not sch:
        return []
    cells = voronoi_diagram(MultiPoint([(s["lon"], s["lat"]) for s in sch]), envelope=dist.envelope.buffer(0.5))
    out = []
    for c in cells.geoms:
        s = next((s for s in sch if c.contains(Point(s["lon"], s["lat"]))), None)
        if s:
            g = polys(c.intersection(dist))
            if g is not None and not g.is_empty:
                out.append((s, g, "approximate", None))
    for b, a in twins.items():
        sb = next((x for x in sch_all if x["name"] == b), None)
        ga = next((g for s, g, q, n in out if s["name"] == a), None)
        if sb and ga is not None:
            out.append((sb, ga, "approximate", f"Shares one catchment with {a}."))
    return out


def feeders(sd, groups, elem_items, note):
    """Secondary areas as the union of their feeder elementaries' areas (district feeder list).
    Elementaries the list doesn't mention join the nearest listed secondary."""
    from match_schools import norm
    sec = schools(sd, "secondary")
    key = lambda n: set(norm(re.sub(r"\(.*?\)", "", n)).split()) - {"school", "ecole", "community", "elementary", "secondary"}
    find = lambda n, pool: next((s for s in pool if key(n) and key(n) <= key(s["name"])), None)
    acc = {}
    used = set()
    for sname, elems in groups.items():
        ss = find(sname, sec)
        if not ss:
            print(f"  SD{sd} feeders: no secondary '{sname}'"); continue
        for en in elems:
            it = next((it for it in elem_items if key(en) and key(en) <= key(it[0]["name"])), None)
            if it is None:
                print(f"  SD{sd} feeders: '{en}' has no elementary area"); continue
            acc.setdefault(ss["id"], [ss, []])[1].append(it[1]); used.add(it[0]["id"])
    for s, g, q, n in elem_items:  # unlisted elementaries: nearest listed secondary
        if s["id"] in used or not acc:
            continue
        best = min(acc.values(), key=lambda v: Point(v[0]["lon"], v[0]["lat"]).distance(Point(s["lon"], s["lat"])))
        best[1].append(g)
    return [(ss, polys(unary_union(gs)), "approximate", note) for ss, gs in acc.values()]


_LAND = None
def land_mask():
    """Land: detailed basemap coastlines inside the drawn regions, BC's outline (minus bays) elsewhere."""
    global _LAND
    if _LAND is None:
        regs = load_yaml(ROOT / "registry" / "regions.yaml")
        parts, boxes = [], []
        for r in regs:
            p = BUILD / f"basemap_{r['id']}.json"
            if p.exists():
                b = json.load(open(p))
                parts += [Polygon(poly[0], poly[1:]).buffer(0) for poly in b["land"]]
                boxes.append(box(*b["bbox"]))
        coarse = valid(shape(json.load(open(BUILD / "bc_land.json"))["geometry"]))
        _LAND = valid(unary_union(parts + [coarse.difference(unary_union(boxes))]))
    return _LAND


def feature(sd, s, g, q, note):
    fr = s.get("fraser") or {}
    g = g.simplify(0.00004, preserve_topology=True)
    return {"type": "Feature", "geometry": json.loads(json.dumps(mapping(g)), parse_float=lambda v: round(float(v), 6)),
            "properties": {"key": s["name"].lower(), "sd": sd, "quality": q, "school": s["name"], "school_id": s["id"],
                           "lat": s["lat"], "lon": s["lon"], "rank": fr.get("rank"), "pct": None if fr.get("pct") is None else round(fr["pct"], 3),
                           "rating": fr.get("rating"), "note": note}}


def build(sd, cfg, land):
    res, elem_items = {}, []
    for level in ("elementary", "middle", "secondary"):
        src = (cfg.get(level) or {})
        if level == "middle" and not cfg.get("middle_schools"):
            continue
        kind = src.get("kind", "nearest")
        if kind == "feeders":
            items = feeders(sd, src["groups"], elem_items, src.get("note"))
            print(f"  SD{sd} {level}: {len(items)} areas from feeder lists")
        elif kind == "lines":
            items = lines_to_areas(sd, ROOT / src["path"], level, src.get("gap_m", 5), src.get("quality"), src.get("note"), src.get("extra"))
        elif kind == "polygons":
            items = arcgis_polygons(sd, ROOT / src["path"], level, src["name_field"], src.get("quality", "official"), src.get("note"))
        elif kind == "polygons+nearest":  # the district maps one town only: traced there, nearest-school areas for the rest
            items = arcgis_polygons(sd, ROOT / src["path"], level, src["name_field"], src.get("quality", "traced"), src.get("note"))
            done = {it[0]["id"] for it in items}
            mapped = unary_union([it[1] for it in items if it[1] is not None])
            # nearest_all: the map covers one town only, so outside it every school of the level (mapped ones too)
            # keeps its nearest-school area; a mapped school's outside part is joined to its polygon
            rest = [x for x in schools(sd, level) if src.get("nearest_all") or x["id"] not in done]
            more = nearest(sd, level, land, cfg.get("pairs", []) if level == "elementary" else (), sch=rest)
            byid = {it[0]["id"]: i for i, it in enumerate(items)}
            for x, g, q, n in more:
                g = polys(g.difference(mapped)) if g is not None else None
                if g is None or g.is_empty:
                    continue
                if x["id"] in byid:
                    s0, g0, q0, n0 = items[byid[x["id"]]]
                    items[byid[x["id"]]] = (s0, polys(unary_union([g0, g])), q0, " ".join(v for v in (n0, src.get("outside_note")) if v) or None)
                else:
                    items.append((x, g, q, n))
            print(f"  SD{sd} {level}: {len(done)} traced + {len(more)} nearest-school areas")
        else:
            items = nearest(sd, level, land, cfg.get("pairs", []) if level == "elementary" else ())
            print(f"  SD{sd} {level}: {len(items)} nearest-school areas")

        # the district's own words: a note for the level's areas (nearest-school areas too) and per-school descriptions
        sn = cfg.get("school_notes") or {}
        lvl_note = src.get("note") if kind == "nearest" else None
        items = [(s, g, q, " ".join(x for x in (n, lvl_note, sn.get(s["name"])) if x) or None) for s, g, q, n in items]
        if level == "elementary":
            elem_items = items
        if cfg.get("clip_land"):
            items = [(it[0], polys(it[1].intersection(land_mask())), it[2], it[3]) for it in items if it[1] is not None]
        res[level] = [feature(sd, *it) for it in items if it[1] is not None]
    dump_json({"type": "FeatureCollection", "features": res["elementary"]}, BUILD / "catchments" / f"{sd}.prov.geojson")
    for level in ("middle", "secondary"):
        p = BUILD / "levels" / f"{level}.{sd}.geojson"
        if level in res and res[level]:
            dump_json({"type": "FeatureCollection", "features": res[level]}, p)
        elif p.exists():
            p.unlink()
    return res


def default_cfg(sd):
    """A district with no province.yaml entry: nearest-school areas; middle level if it runs 2+ middle schools."""
    reg = {e["sd"]: e for e in load_yaml(ROOT / "registry" / "districts.yaml")}
    return {"sd": sd, "name": reg.get(sd, {}).get("name", ""), "middle_schools": len(schools(sd, "middle")) >= 2,
            "source": "Approximate: nearest school, clipped to built-up land where mapped"}


FI_NOTE = ("French immersion: the area shown is simply where this is the nearest immersion school. Entry is usually by "
           "application or lottery, and districts set their own immersion boundaries; check with the district. "
           "Test results are for the whole school, not the immersion program alone.")


def french_schools(sd):
    """Public schools BC's register flags as offering early or late French immersion, at elementary grades
    (a secondary that continues immersion is not an entry point, so it is left out)."""
    import unicodedata
    raw = {f["properties"]["SOURCE_DATA_ID"]: f["properties"] for f in json.load(open(ROOT / "data/raw/bcgw/schools_raw.json"))["features"]}
    out = []
    for s in SCHOOLS:
        p = raw.get(s["id"])
        if not p or s["sd"] != sd or s["category"] != "Public School" or s["facility"] != "Standard School" or s["francophone"]:
            continue
        if "YES" not in (p.get("EARLY_FRENCH_IMMERSION_OFFERED"), p.get("LATE_FRENCH_IMMERSION_OFFERED")):
            continue
        lvl = p.get("SCHOOL_EDUCATION_LEVEL") or ""
        nm = s["name"]
        if re.search(r"Secondary|Senior|Collegiate|\bHigh\b", nm) and not re.search(r"Elem", nm) or lvl in ("Secondary", "Senior Secondary"):
            continue
        out.append(s)
    # entry is at Kindergarten (early) or Grade 6 (late): a nearest-school split mixing K-5 and middle schools would send
    # a Kindergarten family to a middle school, so middle schools only count where the district has no other
    elem = [s for s in out if not re.search(r"\bMiddle\b", s["name"])]
    keep_middle = next((e.get("french_keep_middle") for e in load_yaml(ROOT / "registry" / "province.yaml") if e["sd"] == sd), False)
    return out if keep_middle else (elem or out)   # keep_middle: late immersion starts at a middle school in part of the district


def french(sds):
    """levels/french.<sd>.geojson: nearest-immersion-school areas, for every district with an immersion school."""
    land = settled()
    n = 0
    for sd in sds:
        sch = french_schools(sd)
        p = BUILD / "levels" / f"french.{sd}.geojson"
        if not sch:
            p.unlink(missing_ok=True); continue
        traced = ROOT / "data" / "raw" / str(sd) / "traced_french.geojson"
        located = ROOT / "data" / "raw" / str(sd) / "blocks_french.geojson"   # from School Locator answers (locator_blocks.py LEVEL=french)
        if located.exists():
            items = arcgis_polygons(sd, located, "french", "School", "located",
                                    "Drawn from the district's School Locator answers (its immersion school for each address), one city block "
                                    "at a time. Entry is usually by application or lottery. "
                                    "Test results are for the whole school, not the immersion program alone.")
            fs = [feature(sd, *it) for it in items if it[1] is not None]
        elif traced.exists():  # the district publishes immersion areas (traced from its map)
            own_note = any(f["properties"].get("Note") for f in json.load(open(traced))["features"])  # says where it came from
            items = arcgis_polygons(sd, traced, "french", "School", "traced",
                                    ("" if own_note else "French immersion area from the district's map. ") +
                                    "Entry is usually by application or lottery. "
                                    "Test results are for the whole school, not the immersion program alone.")
            items = [(s, polys(g.intersection(land_mask())), q, n) for s, g, q, n in items]
            fs = [feature(sd, *it) for it in items if it[1] is not None]
        else:
            items = nearest(sd, "elementary", land, sch=sch, only_note="The district's only French immersion school.")
            own = next((e.get("french_note") for e in load_yaml(ROOT / "registry" / "province.yaml") if e["sd"] == sd), None)
            fs = [feature(sd, s, g, "approximate", own or " ".join(x for x in (note, FI_NOTE) if x)) for s, g, q, note in items if g is not None]
        dump_json({"type": "FeatureCollection", "features": fs}, p)
        n += len(fs)
    print(f"French immersion: {n} schools in {sum(1 for sd in sds if (BUILD / 'levels' / f'french.{sd}.geojson').exists())} districts")


def main(sds):
    cfg = {e["sd"]: e for e in load_yaml(ROOT / "registry" / "province.yaml")}
    for sd in sds:
        cfg.setdefault(sd, default_cfg(sd))
    land = settled()
    for sd in sds:
        print(f"SD{sd} {cfg[sd].get('name', '')}")
        build(sd, cfg[sd], land)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--french"]:  # python3 province.py --french 35 36 ... (every district on the map)
        french([int(a) for a in sys.argv[2:]])
    else:
        main([int(a) for a in sys.argv[1:]])
