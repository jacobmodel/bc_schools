"""Zealty-integration demo artifact for Metro Vancouver (no listing data inside: listings are fetched live in the
viewer's browser through the viewer's own Zealty connector).
Out: dist/zealty-demo/{index.html, catchments.json, basemap.json, tiles/*.json}"""
import csv, json, re, shutil
from shapely.geometry import shape, Point, mapping
from shapely.ops import unary_union
from common import ROOT, BUILD, RAW, dump_json, load_yaml, valid

OUT = ROOT / "dist" / "zealty-demo"
SDS = [35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 33, 34, 75, 61, 62, 63, 23, 22, 73, 68, 69, 71, 57]
SDS += [48, 46, 79, 67, 72, 83, 5, 8, 20, 27, 28, 59, 60, 82, 91, 6, 70,            # batch 6
        51, 58, 52, 53, 64, 74, 78, 85, 47, 54, 10, 81, 84, 19, 49, 50, 87, 92]   # batch 7 (SD93 francophone has no catchments)
MUNI_REGION = {"Vancouver": "vancouver-city", "Burnaby": "mapby", "Richmond": "mapri", "Surrey": "surrey-city",
               "White Rock": "white-rock", "Coquitlam": "coquitlam", "Port Coquitlam": "port-coquitlam",
               "Port Moody": "mappm", "Anmore": "mappm", "Belcarra": "mappm", "New Westminster": "mapnw",
               "Langley - City": "langley", "Langley - District": "langley", "Maple Ridge": "maple-ridge",
               "Pitt Meadows": "pitt-meadows", "North Vancouver - City": "mapnv", "North Vancouver - District": "mapnv",
               "West Vancouver": "mapwv", "Delta": "delta*",
               "Abbotsford": "mapfv-abbotsford", "Mission": "mapfv-mission", "Chilliwack": ["chilliwack", "sardis"],
               "Victoria": "victoria*", "Saanich": "saanich*", "Oak Bay": "oak-bay", "Esquimalt": "esquimalt", "View Royal": "view-royal",
               "Colwood": "colwood", "Langford": "langford", "Metchosin": "metchosin", "Highlands": "highlands", "Sooke": "sooke",
               "Central Saanich": "saanich-central", "North Saanich": "saanich-north", "Sidney": "sidney",
               "Kelowna": "kelowna", "West Kelowna": "kelowna", "Lake Country": "kelowna", "Peachland": "kelowna",
               "Vernon": "vernon", "Coldstream": "vernon", "Spallumcheen": "vernon", "Kamloops": "kamloops",
               "Nanaimo": "nanaimo", "Lantzville": "nanaimo", "Ladysmith": "cowichan-valley", "North Cowichan": "cowichan-valley",
               "Parksville": "parksville-qualicum", "Qualicum Beach": "parksville-qualicum",
               "Courtenay": "comox-valley", "Comox": "comox-valley", "Cumberland": "comox-valley",
               "Prince George": "prince-george", "Squamish": "squamish", "Whistler": "whistler", "Pemberton": "whistler",
               "Sechelt": "sunshine-coast", "Gibsons": "sunshine-coast", "Powell River": "powell-river",
               "Campbell River": "campbell-river", "Port Alberni": "port-alberni", "Tofino": "port-alberni", "Ucluelet": "port-alberni",
               "Duncan": "cowichan-valley", "Lake Cowichan": "cowichan-valley", "Penticton": "south-okanagan",
               "Summerland": "south-okanagan", "Oliver": "south-okanagan", "Osoyoos": "south-okanagan", "Keremeos": "south-okanagan",
               "Princeton": "south-okanagan", "Salmon Arm": "shuswap", "Revelstoke": "shuswap", "Enderby": "vernon", "Armstrong": "vernon",
               "Dawson Creek": "south-peace", "Chetwynd": "south-peace", "Tumbler Ridge": "south-peace", "Hope": "hope",
               "Nelson": "kootenays", "Castlegar": "kootenays", "Trail": "kootenays", "Rossland": "kootenays", "Cranbrook": "kootenays",
               "Kimberley": "kootenays", "Fernie": "kootenays", "Creston": "kootenays", "Invermere": "kootenays", "Golden": "kootenays",
               "Grand Forks": "kootenays", "Nakusp": "kootenays", "Kaslo": "kootenays", "Sparwood": "kootenays", "Elkford": "kootenays"}
REGION_NAME = {"vancouver-city": "Vancouver", "mapby": "Burnaby", "mapri": "Richmond", "surrey-city": "Surrey",
               "white-rock": "White Rock", "coquitlam": "Coquitlam", "port-coquitlam": "Port Coquitlam",
               "mappm": "Port Moody", "mapnw": "New Westminster", "langley": "Langley", "maple-ridge": "Maple Ridge",
               "pitt-meadows": "Pitt Meadows", "mapnv": "North Vancouver", "mapwv": "West Vancouver",
               "delta": "North Delta", "ladner": "Ladner", "tsawwassen": "Tsawwassen",
               "mapfv-abbotsford": "Abbotsford", "mapfv-mission": "Mission", "chilliwack": "Chilliwack", "sardis": "Sardis",
               "chilliwack-rural": "Chilliwack rural", "victoria-city": "Victoria", "victoria-west": "Victoria West",
               "saanich-east": "Saanich East", "saanich-west": "Saanich West", "oak-bay": "Oak Bay", "esquimalt": "Esquimalt",
               "view-royal": "View Royal", "colwood": "Colwood", "langford": "Langford", "metchosin": "Metchosin", "highlands": "Highlands",
               "sooke": "Sooke", "saanich-central": "Central Saanich", "saanich-north": "North Saanich", "sidney": "Sidney",
               "kelowna": "Kelowna & area", "vernon": "Vernon & area", "kamloops": "Kamloops & area",
               "nanaimo": "Nanaimo", "cowichan-valley": "Cowichan Valley", "parksville-qualicum": "Parksville & Qualicum", "comox-valley": "Comox Valley",
               "prince-george": "Prince George", "squamish": "Squamish", "whistler": "Whistler", "sunshine-coast": "Sunshine Coast",
               "powell-river": "Powell River", "campbell-river": "Campbell River", "port-alberni": "Port Alberni", "south-okanagan": "Penticton & area",
               "shuswap": "Shuswap", "south-peace": "South Peace", "hope": "Hope", "kootenays": "Kootenays"}
DEFAULT_REGION = {35: "langley", 36: "surrey-city", 37: "delta", 38: "mapri", 39: "vancouver-city", 40: "mapnw",
                  41: "mapby", 42: "maple-ridge", 43: "coquitlam", 44: "mapnv", 45: "mapwv",
                  33: "chilliwack-rural", 34: "mapfv-abbotsford", 75: "mapfv-mission",
                  61: "victoria-city", 62: "langford", 63: "saanich-central", 23: "kelowna", 22: "vernon", 73: "kamloops",
                  68: "nanaimo", 69: "parksville-qualicum", 71: "comox-valley",
                  48: "squamish", 46: "sunshine-coast", 79: "cowichan-valley", 67: "south-okanagan", 72: "campbell-river",
                  83: "shuswap", 5: "kootenays", 6: "kootenays", 8: "kootenays", 10: "kootenays", 20: "kootenays", 51: "kootenays",
                  59: "south-peace", 70: "port-alberni", 47: "powell-river", 78: "hope", 84: "north-island", 85: "north-island",
                  64: "gulf-islands", 53: "south-okanagan", 19: "shuswap", 57: "prince-george"}
BUFFER_M = {"vancouver-city": 700, "mapby": 800, "mapri": 900, "mapnv": 700, "mapwv": 700,
            "surrey-city": 1600, "coquitlam": 900, "langley": 2500, "maple-ridge": 1800,
            "mapfv-abbotsford": 2200, "mapfv-mission": 2200, "chilliwack": 1800, "sardis": 1800}
MIDDLE_SDS = {40, 43, 33, 34, 75, 61, 62, 63, 23}
PARTIAL_MIDDLE = {35, 8, 71}  # middle schools for some areas only (Langley; Nelson and Slocan Valley; Lake Trail and Cumberland): elsewhere K-7 areas show
METRO_FIXED = {35, 36, 37, 38, 39, 40, 41, 42, 43, 44, 45}  # Metro plans stay exactly as tuned  # districts where every student attends a Grades 6-8 middle school
FSA_MIN_SHARE = 0.15  # use FSA filters when the catchment covers at least this share of its FSAs
DEG = 1 / 80000  # ~1 m in degrees at this latitude (good enough for buffers)


def delta_region(g):
    c = g.representative_point()
    if c.y > 49.1 and c.x > -123.0:
        return "delta"
    return "tsawwassen" if c.y < 49.04 else "ladner"


def main():
    reg = {e["sd"]: e for e in load_yaml(ROOT / "registry" / "districts.yaml")}
    prov_src = {e["sd"]: e["source"] for e in load_yaml(ROOT / "registry" / "province.yaml") if e.get("source")}
    hoods_all = json.load(open(ROOT / "registry" / "zealty_neighbourhoods.json"))
    gns = {}
    for f in [f for p in sorted((RAW / "basemap").glob("*/names.json")) for f in json.load(open(p))["features"]]:
        if f["geometry"]:
            gns.setdefault(f["properties"]["GEOGRAPHICAL_NAME"].lower(), f["geometry"]["coordinates"][:2])
    hand = {(r["region"], r["name"]): (float(r["lon"]), float(r["lat"]))
            for r in csv.DictReader(open(ROOT / "registry" / "zealty_hood_points.csv"))}
    hoods = {}
    for rg, names in hoods_all.items():
        for nm in names:
            base = re.sub(r"\s+(VE|VW|BN|BS|BE|RI|CQ|PQ|PM|NW|MR|PI|BC|NV|WV|Surrey|Langley)$", "", nm).lower()
            pt = hand.get((rg, nm)) or gns.get(base)
            if pt:
                hoods.setdefault(rg, []).append((nm, Point(pt)))
            else:
                print("no point for", rg, nm)
    munis = [(f["properties"]["ADMIN_AREA_ABBREVIATION"], shape(f["geometry"]).buffer(0))
             for p in sorted((RAW / "basemap").glob("*/municipalities.json")) for f in json.load(open(p))["features"]]
    fsas = [(f["properties"]["fsa"], shape(f["geometry"]).buffer(0))
            for f in json.load(open(RAW / "fsa" / "fsa_bc.geojson"))["features"]]  # StatCan 2021 FSA boundaries, all of BC
    sp = {r["bcgw_id"]: r for r in csv.DictReader(open(ROOT / "research" / "student_percentiles.csv")) if r["bcgw_id"]}
    num = lambda v: None if v in ("", None) else float(v)

    from boundary_streets import load_roads, edges_for
    roads = load_roads()
    sec = {r["bcgw_id"]: r for r in csv.DictReader(open(ROOT / "research" / "secondary_scores.csv")) if r["bcgw_id"]}
    # value-added proxy (research/value_added.py), keyed by mincode -> bcgw_id via school_scores
    m2b = {r["mincode"].split(".")[0].zfill(8): r["bcgw_id"] for r in csv.DictReader(open(ROOT / "research" / "school_scores.csv")) if r["bcgw_id"]}
    for r in csv.DictReader(open(ROOT / "research" / "student_percentiles.csv")):
        if r["bcgw_id"]: m2b.setdefault(r["mincode"].split(".")[0].zfill(8), r["bcgw_id"])
    flags = {m2b[r["mincode"].zfill(8)]: r for r in csv.DictReader(open(ROOT / "research" / "school_growth.csv")) if r["mincode"].zfill(8) in m2b}
    # growth percentiles + value-added from the "BC educational value-added scores" session (its artifact's data.json)
    vad = json.load(open(ROOT / "research" / "raw" / "va_session" / "data.json"))
    growth = {m2b[v["id"]]: v for v in vad["schools"] if v["id"] in m2b and v.get("mgp") is not None}
    progs = list(csv.DictReader(open(ROOT / "registry" / "programs.csv")))
    def programs(sd, school):
        return sorted({r["program"] for r in progs if int(r["sd"]) == sd and r["school"] in ("*", school)})
    sls = json.load(open(ROOT / "research" / "sls_key.json"))

    def sources(level):
        if level == "elementary":
            for sd in SDS:
                q = reg[sd]["quality"]
                path = BUILD / "catchments" / (f"{sd}.prov.geojson" if (BUILD / "catchments" / f"{sd}.prov.geojson").exists()
                                               else f"{sd}.geojson" if q in ("official", "traced") else f"{sd}.voronoi.geojson")
                for f in json.load(open(path))["features"]:
                    yield sd, f
        else:
            # (the middle view's K-7 filler is composed in the page from the elementary layer, so not duplicated here)
            for path in [q for q in [BUILD / "levels" / f"{level}.geojson"] if q.exists()] + sorted((BUILD / "levels").glob(f"{level}.*.geojson")):
                for f in json.load(open(path))["features"]:
                    if f["properties"]["sd"] in SDS:
                        yield f["properties"]["sd"], f

    OUT.mkdir(parents=True, exist_ok=True)

    # which middle / secondary catchments each elementary catchment feeds (by area overlap), with their headline numbers
    import unicodedata
    page_slug = lambda sd, name: "sd%d-%s" % (sd, re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name.lower()))))
    upper = {}
    for lv in ("middle", "secondary"):
        upper[lv] = []
        for f in [f for path in [BUILD / "levels" / f"{lv}.geojson"] + sorted((BUILD / "levels").glob(f"{lv}.*.geojson")) for f in json.load(open(path))["features"]]:
            pp = f["properties"]; G = shape(f["geometry"]).buffer(0)
            if lv == "secondary":
                r2 = sec.get(pp.get("school_id"))
                nums = {"assess": num(r2["assess_pct"]), "exceeding": num(r2["extending"]), "meeting": num(r2["proficient"])} if r2 else {}
            else:
                r2 = sp.get(pp.get("school_id"))
                nums = {"median": num(r2["all_p50"]), "exceeding": num(r2["all_exceeding"]), "meeting": num(r2["all_meeting_or_exceeding"])} if r2 else {}
            pr = programs(pp["sd"], pp["school"]) if lv == "secondary" else []
            upper[lv].append((G, {"school": pp["school"], "slug": page_slug(pp["sd"], pp["school"]), "quality": pp["quality"], **nums,
                                  **({"programs": pr} if pr else {})}))

    def feeds(g):
        out = {}
        g = g.buffer(0)
        for lv, lst in upper.items():
            hits = []
            for G, info in lst:
                if G.intersects(g):
                    share = G.intersection(g).area / g.area
                    if share >= 0.05:
                        hits.append({**info, "share": round(share, 2)})
            if hits:
                out[lv] = sorted(hits, key=lambda h: -h["share"])[:3]
        return out

    by_level, cuts_all, srcs_all = {}, {}, {}
    for level in ("elementary", "middle", "secondary", "french"):
      feats, stats = [], {}
      for sd, f in sources(level):
        if True:
            p, g = f["properties"], shape(f["geometry"])
            if not g.is_valid:
                g = g.buffer(0)  # a traced outline can self-touch after simplifying
            if not p.get("school_id") and g.area < 0.05e6 * DEG * DEG:
                continue  # tiny unnamed remnant
            quality = p["quality"] if p["quality"] in ("official", "traced", "partial") else "approximate"
            # Zealty search plan: one entry per municipality the catchment overlaps (>3% of its area)
            plan = {}
            for name, mg in munis:
                rg = MUNI_REGION.get(name) or (name if sd not in METRO_FIXED else None)  # Zealty takes a proper place name too
                if not rg or not g.intersects(mg):
                    continue
                part = g.intersection(mg)
                school_in = p.get("lon") is not None and mg.contains(Point(p["lon"], p["lat"]))
                if part.area < 0.03 * g.area and not school_in:  # a big rural area still searches the town its school is in
                    continue
                if rg == "delta*":
                    rg = delta_region(part)
                elif rg in ("victoria*", "saanich*"):  # Zealty splits these two by area: west of the harbour / of Hwy 17
                    x = part.representative_point().x
                    rg = ("victoria-west" if x < -123.383 else "victoria-city") if rg == "victoria*" else ("saanich-west" if x < -123.385 else "saanich-east")
                codes = rg if isinstance(rg, list) else [rg]
                if len(codes) > 1:  # a city Zealty splits into several codes (Chilliwack / Sardis): use those with hoods nearby
                    buf = part.buffer(max(BUFFER_M.get(c, 1500) for c in codes) * DEG)
                    near = [c for c in codes if any(buf.contains(pt) for _, pt in hoods.get(c, []))]
                    codes = near or [min(codes, key=lambda c: min((part.distance(pt) for _, pt in hoods.get(c, [])), default=9))]
                for c in codes:
                    plan[c] = unary_union([plan[c], part]) if c in plan else part
            if not plan:
                plan[DEFAULT_REGION.get(sd) or reg[sd]["name"]] = g
            search = []
            for rg, part in plan.items():
                areas = []
                if rg in BUFFER_M:
                    buf = part.buffer(BUFFER_M[rg] * DEG)
                    areas = sorted(nm for nm, pt in hoods.get(rg, []) if buf.contains(pt))
                    if not areas:  # nothing near: take the nearest two neighbourhoods
                        areas = sorted(nm for nm, pt in sorted(hoods.get(rg, []), key=lambda h: part.distance(h[1]))[:2])
                entry = {"region": rg, "areas": areas}
                # Postal FSAs narrow the search further (Zealty ANDs postalCode with areaNames). Only worth the extra
                # calls where the FSAs hug the catchment; big suburban FSAs (e.g. V4N) add nothing.
                hit = [(c, fg) for c, fg in fsas if fg.intersects(part) and fg.intersection(part).area > 0.03 * part.area]
                if hit and (len(hit) <= 4 and part.area / unary_union([fg for _, fg in hit]).area >= FSA_MIN_SHARE
                            or not areas and len(hit) <= 6):  # no located neighbourhoods: postal areas are the only narrowing
                    entry["fsa"] = sorted(c for c, _ in hit)
                search.append(entry)
            s = sp.get(p.get("school_id")) if level != "secondary" else None
            st = None
            if level == "secondary" and sec.get(p.get("school_id")):
                r2 = sec[p["school_id"]]
                st = {"p50": num(r2["assess_pct"]), "exceeding": num(r2["extending"]), "meeting_or_exceeding": num(r2["proficient"]),
                      "writers": int(r2["writers"]), "kind": "grad"}
            if s:
                st = {k: num(s[f"all_{k}"]) for k in ("p20", "p50", "p80", "mean", "exceeding", "meeting_or_exceeding")}
                st.update({f"{k}_ci": [num(s[f"all_{k}_lo90"]), num(s[f"all_{k}_hi90"])]
                           for k in ("p20", "p50", "p80", "exceeding", "meeting_or_exceeding")})
                st.update(nonpart=num(s["nonpart_rate"]), years=int(s["years"]), writers=int(s["writer_tests"]),
                          flags=s["flags"])
            gr = growth.get(p.get("school_id")) if level != "secondary" else None
            if gr and st is not None:
                fl = flags.get(p.get("school_id")) or {}
                r1 = lambda v: None if v is None else round(float(v), 1)
                st.update(growth=r1(gr["mgp"]), growth_num=r1(gr.get("mgn")), growth_lit=r1(gr.get("mgl")),
                          va=r1(gr.get("pc")), va_lo=r1(gr.get("lo")), va_hi=r1(gr.get("hi")),
                          va_call="top" if gr.get("st") else "bottom" if gr.get("sb") else None,
                          growth_size=round(float(fl["size_change"]), 2) if fl.get("size_change") else None,
                          **({"growth_flag": fl["flag"]} if fl.get("flag") else {}))
            stats[quality] = stats.get(quality, 0) + 1
            from shapely import set_precision  # snap to a 1e-5° grid (~1 m): valid by construction, unlike plain rounding
            geom = json.loads(json.dumps(mapping(set_precision(shape(f["geometry"]).buffer(0), 1e-5))))
            feats.append({"type": "Feature", "geometry": geom, "properties": {
                "key": str(p["key"]), "sd": sd, "district": reg[sd]["name"], "quality": quality,
                "school": p["school"], "lat": p.get("lat"), "lon": p.get("lon"),
                "fraser": {"rank": p.get("rank"), "pct": p.get("pct"), "rating": p.get("rating")},
                "students": st, "note": p.get("note"), "locator": reg[sd].get("locator"),
                **({"programs": programs(sd, p["school"])} if level == "secondary" and programs(sd, p["school"]) else {}),
                "search": search, "edges": edges_for(g, roads), **({"k7": True} if p.get("k7") else {}),
                **({"feeds": feeds(g)} if level == "elementary" else {})}})
      srcs = {str(sd): reg[sd].get("attribution") or prov_src.get(sd) or ("Approximate: nearest-school areas from BC school locations"
                                                      if reg[sd]["quality"] == "none" else reg[sd].get("source"))
              for sd in SDS}
      import numpy as np
      qs = [50, 60, 70, 80, 90, 95]  # % metrics: cut at the BC school distribution, bottom half = one colour
      if level == "secondary":
          vals = list(sec.values())
          cuts = {"median": [50, 60, 70, 80, 90, 95], "fraser": [50, 60, 70, 80, 90, 95],
                  "exceeding": [round(float(v)) for v in np.percentile([float(r["extending"]) for r in vals if r["extending"]], qs)],
                  "meeting": [round(float(v)) for v in np.percentile([float(r["proficient"]) for r in vals if r["proficient"]], qs)]}
      else:
          allsp = list(sp.values())
          cuts = {"median": [50, 55, 60, 65, 70, 80], "fraser": [50, 60, 70, 80, 90, 95],
                  "exceeding": [round(float(v)) for v in np.percentile([float(r["all_exceeding"]) for r in allsp if r["all_exceeding"]], qs)],
                  "meeting": [round(float(v)) for v in np.percentile([float(r["all_meeting_or_exceeding"]) for r in allsp if r["all_meeting_or_exceeding"]], qs)]}
      cuts["growth"] = [50, 60, 70, 80, 90, 95]
      by_level[level] = feats; cuts_all[level] = cuts; srcs_all.update(srcs)
      print(level, len(feats), "catchments", stats, "cuts", cuts)
    write_layout(by_level, cuts_all, srcs_all, reg, sls)


LV = {"elementary": "e", "middle": "m", "secondary": "s", "french": "f"}


def write_layout(by_level, cuts_all, srcs, reg, sls):
    """Province-scale layout: a small index, one file per district per level, one basemap bundle per region.
    index.json            districts (bbox, region, middle model), regions, school search list, cuts, sources
    d/<e|m|s>/<sd>.json   catchments for one district at one level
    r/<region>/base.json  basemap bundle; r/<region>/t/<i_j>.json detail tiles; r/<region>/streets.json
    overview.json         coarse BC land + district outlines for zoomed-out views"""
    for old in ("catchments.json", "catchments_middle.json", "catchments_secondary.json", "basemap.json", "streets.json"):
        (OUT / old).unlink(missing_ok=True)
    for d in ("tiles", "d", "r"):
        if (OUT / d).exists():
            shutil.rmtree(OUT / d)
    regions = load_yaml(ROOT / "registry" / "regions.yaml")
    dgeo = {int(f["properties"]["SCHOOL_DISTRICT_NUMBER"]): f for f in json.load(open(RAW / "bcgw" / "districts_raw.json"))["features"]}
    districts, schools = {}, []
    for level, feats in by_level.items():
        per = {}
        for f in feats:
            per.setdefault(f["properties"]["sd"], []).append(f)
        for sd, fs in per.items():
            dump_json({"type": "FeatureCollection", "features": fs}, OUT / "d" / LV[level] / f"{sd}.json")
            g = unary_union([shape(f["geometry"]).buffer(0) for f in fs])
            d = districts.setdefault(sd, {"name": reg[sd]["name"], "quality": reg[sd]["quality"], "levels": {}})
            d["levels"][LV[level]] = len(fs)
            b = g.bounds
            ob = d.get("bbox")
            d["bbox"] = [round(v, 4) for v in (b if not ob else (min(ob[0], b[0]), min(ob[1], b[1]), max(ob[2], b[2]), max(ob[3], b[3])))]
            for f in fs:
                p = f["properties"]
                st = p.get("students") or {}
                r0 = lambda v: None if v is None else round(v)
                # figures for the zoomed-out school bubbles: [median, exceeding, meeting, growth, fraser]
                m = [r0(st.get("p50")), r0(st.get("exceeding")), r0(st.get("meeting_or_exceeding")),
                     None if st.get("growth_flag") else r0(st.get("growth")), r0((p.get("fraser") or {}).get("pct"))]
                schools.append([p["school"], sd, LV[level], p.get("lat"), p.get("lon"), m])
    for sd, d in districts.items():
        d["middle"] = "full" if sd in MIDDLE_SDS or (d["levels"].get("m") and sd not in PARTIAL_MIDDLE) else ("partial" if d["levels"].get("m") else None)
        c = shape(dgeo[sd]["geometry"]).buffer(0).representative_point() if sd in dgeo else None
        d["region"] = next((r["id"] for r in regions if c is not None and r["bbox"][0] <= c.x <= r["bbox"][2] and r["bbox"][1] <= c.y <= r["bbox"][3]), regions[0]["id"])
    reg_out, packed_streets = [], {}
    for r in regions:
        tag = r["id"]
        if not (BUILD / f"basemap_{tag}.json").exists():
            continue
        bm = json.load(open(BUILD / f"basemap_{tag}.json"))
        bm.pop("road_labels", None) if not bm.get("road_labels") else None
        if r.get("auto_sea") or tag.startswith("sd"):
            # small town regions are packed into ONE file (basemap + detail tiles), and their street search lists into one
            # shared file: an artifact holds at most 512 files, and ~70 towns x ~9 files each would not fit
            td = BUILD / f"basemap_{tag}_tiles"
            tiles = {q.stem: json.load(open(q)) for q in sorted(td.glob("*.json"))} if td.exists() else {}
            (OUT / "r").mkdir(parents=True, exist_ok=True)
            dump_json({"base": bm, "t": tiles}, OUT / "r" / f"{tag}.json")
            if (BUILD / f"streets_{tag}.json").exists():
                packed_streets[tag] = json.load(open(BUILD / f"streets_{tag}.json"))
            reg_out.append({"id": tag, "name": r["name"], "bbox": r["bbox"], "tile": bm.get("tile"), "tiles": list(tiles), "pack": 1})
            continue
        dst = OUT / "r" / tag
        dst.mkdir(parents=True, exist_ok=True)
        dump_json(bm, dst / "base.json")
        if (BUILD / f"basemap_{tag}_tiles").exists():
            shutil.copytree(BUILD / f"basemap_{tag}_tiles", dst / "t")
        if (BUILD / f"streets_{tag}.json").exists():
            shutil.copy(BUILD / f"streets_{tag}.json", dst / "streets.json")
        reg_out.append({"id": tag, "name": r["name"], "bbox": r["bbox"], "tile": bm.get("tile"), "tiles": bm.get("tiles", [])})
    if packed_streets:
        dump_json(packed_streets, OUT / "r" / "packed_streets.json")
    # coarse overview: each district outline, simplified (~500 m), for zoomed-out views
    ov = []
    land_p = BUILD / "bc_land.json"  # BC outline minus the Freshwater Atlas bays & channels: keeps the overview off the sea
    LAND = valid(shape(json.load(open(land_p))["geometry"])).simplify(0.006) if land_p.exists() else None
    for sd, f in sorted(dgeo.items()):
        g = shape(f["geometry"]).buffer(0)
        g = (g.intersection(LAND) if LAND is not None else g).simplify(0.012)
        parts = [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon" and q.area > 0.0004]  # drop islets < ~3 km²
        g = unary_union(parts) if parts else g
        ov.append({"type": "Feature", "properties": {"sd": sd, "name": f["properties"].get("SCHOOL_DISTRICT_NAME", ""), "on": sd in districts},
                   "geometry": json.loads(json.dumps(mapping(g)), parse_float=lambda v: round(float(v), 3))})
    # land outside BC, painted neutral so the map background can be sea-blue everywhere: USA (south of 49, plus the
    # Olympic Peninsula), Alberta (east of the BC border), Yukon/NWT (north of 60). Cut by BC's own outline.
    from shapely.geometry import box as _box
    bc = unary_union([shape(f["geometry"]).buffer(0) for f in dgeo.values()]).buffer(0.01)
    outside = unary_union([_box(-123.322, 40, -100, 48.999), _box(-124.75, 40, -123.322, 48.17),
                           _box(-120.1, 48.9, -100, 62), _box(-141, 60.0, -100, 70)]).difference(bc).simplify(0.01)
    ov.append({"type": "Feature", "properties": {"mask": True},
               "geometry": json.loads(json.dumps(mapping(outside)), parse_float=lambda v: round(float(v), 3))})
    dump_json({"type": "FeatureCollection", "features": ov}, OUT / "overview.json")
    dump_json({"districts": {str(k): v for k, v in sorted(districts.items())}, "regions": reg_out, "zregions": REGION_NAME,
               "schools": schools, "cuts": cuts_all, "middle_full": sorted(MIDDLE_SDS),
               "sls": {k: v for k, v in sls.items() if k in [str(x) for x in districts] + ["0", "years"]},
               "sources": {"districts": {str(k): v for k, v in srcs.items()},
                           "fraser": "Fraser Institute, Report Card on British Columbia's Elementary Schools 2026",
                           "students": "BC Ministry of Education FSA open data 2021/22–2025/26 (OGL-BC)",
                           "grad": "BC Graduation Assessments (Numeracy 10, Literacy 10/12) 2021/22–2024/25, BC Data Catalogue (OGL-BC)",
                           "neighbourhoods": "Zealty.ca neighbourhood names; points from BC Geographical Names or hand-placed",
                           "growth": "Growth percentiles and value-added: FSA Grade 4 → 7 cohorts, 'BC School Value-Added' analysis (2022–26 window)",
                           "sls": "BC Student Learning Survey, district level, All Students (OGL-BC)",
                           "programs": "IB/AP from district and school web pages, checked Dec 2026 (not a complete list)",
                           "fsa": "Forward sortation areas: Statistics Canada 2021 boundary file"}}, OUT / "index.json")
    shutil.copy(ROOT / "demo" / "index.html", OUT / "index.html")
    tot = sum(f.stat().st_size for f in OUT.rglob("*") if f.is_file())
    print("files", sum(1 for f in OUT.rglob("*") if f.is_file()), "total", tot // 1024, "KB; index", (OUT / "index.json").stat().st_size // 1024,
          "KB; overview", (OUT / "overview.json").stat().st_size // 1024, "KB")


if __name__ == "__main__":
    main()
    import check_dist  # invariants: file budget, quality labels, sources, no listing data, MLS text, schools inside
    if not check_dist.invariants(OUT):
        raise SystemExit("build_demo: dist checks failed (see above)")
