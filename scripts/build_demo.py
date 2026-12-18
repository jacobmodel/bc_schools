"""The app: every mapped district's catchments at four levels, the basemap, and an index, in dist/zealty-demo/
(published as the Claude artifact; scripts/build_public.py makes the public website from it). No listing data inside:
listings are fetched live in the viewer's browser through the viewer's own Zealty connector.
Config: registry/app.yaml (districts, Zealty search regions), registry/districts.yaml, registry/regions.yaml.
Out: dist/zealty-demo/{index.html, index.json, overview.json, d/<level>/<sd>.json, r/...} (see write_layout)."""
import csv, hashlib, json, multiprocessing, os, re, shutil, time, unicodedata
from collections import defaultdict
import numpy as np
import shapely
from shapely import set_precision
from shapely.geometry import shape, Point, mapping
from shapely.ops import unary_union
from common import ROOT, BUILD, RAW, CACHE, dump_json, load_yaml, valid, districts as bc_districts

OUT = ROOT / "dist" / "zealty-demo"
APP = load_yaml(ROOT / "registry" / "app.yaml")
SDS = APP["districts"]
MUNI_REGION, REGION_NAME, DEFAULT_REGION, BUFFER_M = APP["muni_region"], APP["region_name"], APP["default_region"], APP["buffer_m"]
MIDDLE_SDS, PARTIAL_MIDDLE, METRO_FIXED = set(APP["middle_full"]), set(APP["middle_partial"]), set(APP["metro_fixed"])
FSA_MIN_SHARE = APP["fsa_min_share"]
DEG = 1 / 80000  # ~1 m in degrees at this latitude, for buffers here (province.py uses 1/111000; each is kept as tuned)
LV = {"elementary": "e", "middle": "m", "secondary": "s", "french": "f"}
TILE_BUNDLE = 2  # detail tiles of the big regions go out in 2x2 bundles (the artifact holds at most 512 files)
QUALITIES = ("official", "traced", "partial")  # anything else shows as "approximate"


def pack_line(c):
    """[[x, y], ...] on the 1e-5 degree grid -> [x0, y0, dx1, dy1, ...] in 1e-5 degrees (the page decodes it exactly:
    each value is the integer / 1e5, the same double the decimal text gave)."""
    out, px, py = [], 0, 0
    for x, y in c:
        X, Y = round(x * 1e5), round(y * 1e5)
        if X / 1e5 != x or Y / 1e5 != y:
            raise ValueError(f"coordinate off the 1e-5 grid: {x}, {y}")
        out += [X - px, Y - py]
        px, py = X, Y
    return out


def pack(v):
    """Pack every line or ring in nested coordinate lists (anything else, e.g. a park's name, stays as it is)."""
    if not isinstance(v, list):
        return v
    if v and isinstance(v[0], list) and v[0] and isinstance(v[0][0], (int, float)):
        return pack_line(v)
    return [pack(x) for x in v]


def pack_geometry(g):
    return {"t": {"Polygon": "P", "MultiPolygon": "M"}[g["type"]], "d": pack(g["coordinates"])}


def pack_base(bm):
    """A region's basemap with its land, water, park and road coordinates packed."""
    out = dict(bm)
    for k in ("land", "water", "parks"):
        if k in out:
            out[k] = pack(out[k])
    if "roads" in out:
        out["roads"] = {c: pack(ls) for c, ls in out["roads"].items()}
    return out


def pack_tile(t):
    return {**t, "l": pack(t["l"])} if isinstance(t, dict) else pack(t)


def delta_region(g):
    c = g.representative_point()
    if c.y > 49.1 and c.x > -123.0:
        return "delta"
    return "tsawwassen" if c.y < 49.04 else "ladner"


def num(v):
    return None if v in ("", None) else float(v)


def r1(v):
    return None if v is None else round(float(v), 1)


def page_slug(sd, name):
    return "sd%d-%s" % (sd, re.sub(r"^-|-$", "", re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name.lower()))))


def load_hoods():
    """Zealty neighbourhoods with a point (hand-placed, else BC Geographical Names): {region: [(name, Point)]}."""
    hoods_all = json.load(open(ROOT / "registry" / "zealty_neighbourhoods.json"))
    gns = {}
    for f in [f for p in sorted((RAW / "basemap").glob("*/names.json")) for f in json.load(open(p))["features"]]:
        if f["geometry"]:
            gns.setdefault(f["properties"]["GEOGRAPHICAL_NAME"].lower(), f["geometry"]["coordinates"][:2])
    hand = {(r["region"], r["name"]): (float(r["lon"]), float(r["lat"]))
            for r in csv.DictReader(open(ROOT / "registry" / "zealty_hood_points.csv"))}
    hoods, missing = {}, defaultdict(int)
    for rg, names in hoods_all.items():
        for nm in names:
            base = re.sub(r"\s+(VE|VW|BN|BS|BE|RI|CQ|PQ|PM|NW|MR|PI|BC|NV|WV|Surrey|Langley)$", "", nm).lower()
            pt = hand.get((rg, nm)) or gns.get(base)
            if pt:
                hoods.setdefault(rg, []).append((nm, Point(pt)))
            else:
                missing[rg] += 1
    if missing:  # these regions search by postal area or the region alone (registry/zealty_hood_points.csv places more)
        print(f"neighbourhoods without a point: {sum(missing.values())} ("
              + ", ".join(f"{rg} {n}" for rg, n in missing.items()) + ")")
    return hoods


def _ascii_key(name):
    """school name -> comparable key: accents off, other non-ASCII letters dropped, generic words dropped."""
    t = unicodedata.normalize("NFD", name).encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\b(school|elementary|community|ecole)\b", " ", t)
    return re.sub(r"[^a-z0-9]+", "", t)


def _wild(name):
    """The results file lost letters outside its code page as "?", one per character (e.g. "šx?w?q?????t Crosstown"
    for "šxʷwəq̓ʷəθət Crosstown"): a pattern where each "?" is any one character, matched against the register's name."""
    t = re.sub(r"\s+school$", "", unicodedata.normalize("NFC", name).strip().lower())
    return re.compile(re.escape(t).replace(r"\?", "."))


def fill_bcgw_ids(rows):
    """Rows of research/student_percentiles.csv whose mincode had no BCGW id (newer and renamed schools) get one by
    name within the district, if exactly one public school there matches."""
    reg = defaultdict(list)
    for f in json.load(open(RAW / "bcgw" / "schools_raw.json"))["features"]:
        q = f["properties"]
        if q.get("SCHOOL_CATEGORY") == "Public School" and q.get("DISTRICT_NUMBER"):
            reg[int(q["DISTRICT_NUMBER"])].append((q["SOURCE_DATA_ID"], q["OCCUPANT_NAME"] or ""))
    n = 0
    for r in rows:
        if r["bcgw_id"] or not r.get("district", "").strip().isdigit():
            continue
        cands = reg.get(int(r["district"]), [])
        if "?" in r["school_name"]:
            w = _wild(r["school_name"])
            hit = {i for i, nm in cands if w.fullmatch(re.sub(r"\s+school$", "", unicodedata.normalize("NFC", nm).strip().lower()))}
        else:
            k = _ascii_key(r["school_name"])
            hit = {i for i, nm in cands if _ascii_key(nm) == k}
        if len(hit) == 1:
            r["bcgw_id"] = hit.pop(); n += 1
    return n


class Inputs:
    """Everything the per-catchment properties are built from."""

    def __init__(self):
        self.reg = {e["sd"]: e for e in load_yaml(ROOT / "registry" / "districts.yaml")}
        self.prov_src = {e["sd"]: e["source"] for e in load_yaml(ROOT / "registry" / "province.yaml") if e.get("source")}
        self.hoods = load_hoods()
        self.munis = [(f["properties"]["ADMIN_AREA_ABBREVIATION"], valid(shape(f["geometry"])))
                      for p in sorted((RAW / "basemap").glob("*/municipalities.json")) for f in json.load(open(p))["features"]]
        self.fsas = [(f["properties"]["fsa"], valid(shape(f["geometry"])))  # StatCan 2021 FSA boundaries, all of BC
                     for f in json.load(open(RAW / "fsa" / "fsa_bc.geojson"))["features"]]
        res = ROOT / "research"
        sp_rows = list(csv.DictReader(open(res / "student_percentiles.csv", encoding="utf-8")))
        fill_bcgw_ids(sp_rows)
        self.sp = {}
        for r in sorted((r for r in sp_rows if r["bcgw_id"]), key=lambda r: float(r["writer_tests"] or 0)):
            self.sp[r["bcgw_id"]] = r  # two mincodes for one school (e.g. Mill Bay Nature School): the one with more writers wins
        self.sec = {r["bcgw_id"]: r for r in csv.DictReader(open(res / "secondary_scores.csv")) if r["bcgw_id"]}
        # value-added proxy (research/value_added.py), keyed by mincode -> bcgw_id via school_scores
        m2b = {r["mincode"].split(".")[0].zfill(8): r["bcgw_id"] for r in csv.DictReader(open(res / "school_scores.csv")) if r["bcgw_id"]}
        for r in sp_rows:
            if r["bcgw_id"]:
                m2b.setdefault(r["mincode"].split(".")[0].zfill(8), r["bcgw_id"])
        self.flags = {m2b[r["mincode"].zfill(8)]: r for r in csv.DictReader(open(res / "school_growth.csv")) if r["mincode"].zfill(8) in m2b}
        # growth percentiles + value-added from the "BC educational value-added scores" session (its artifact's data.json)
        vad = json.load(open(res / "raw" / "va_session" / "data.json"))
        self.growth = {m2b[v["id"]]: v for v in vad["schools"] if v["id"] in m2b and v.get("mgp") is not None}
        self.progs = defaultdict(list)
        for r in csv.DictReader(open(ROOT / "registry" / "programs.csv")):
            self.progs[int(r["sd"])].append(r)
        self.sls = json.load(open(res / "sls_key.json"))
        self._fsa_area = {}
        shapely.prepare([g for _, g in self.munis] + [g for _, g in self.fsas])  # faster intersects/contains, same answers
        from boundary_streets import load_roads
        self.roads = load_roads()

    def fsa_union_area(self, codes):
        """Area of the union of these FSAs (memoised: neighbouring catchments share their FSAs)."""
        if codes not in self._fsa_area:
            g = dict(self.fsas)
            self._fsa_area[codes] = unary_union([g[c] for c in codes]).area
        return self._fsa_area[codes]

    def programs(self, sd, school):
        return sorted({r["program"] for r in self.progs.get(sd, []) if r["school"] in ("*", school)})


def sources(level, reg):
    """(sd, feature) of one level, district by district."""
    if level == "elementary":
        for sd in SDS:
            q = reg[sd]["quality"]
            path = BUILD / "catchments" / (f"{sd}.prov.geojson" if (BUILD / "catchments" / f"{sd}.prov.geojson").exists()
                                           else f"{sd}.geojson" if q in ("official", "traced", "located") else f"{sd}.voronoi.geojson")
            for f in json.load(open(path))["features"]:
                yield sd, f
    else:
        # (the middle view's K-7 filler is composed in the page from the elementary layer, so not duplicated here)
        for path in [q for q in [BUILD / "levels" / f"{level}.geojson"] if q.exists()] + sorted((BUILD / "levels").glob(f"{level}.*.geojson")):
            for f in json.load(open(path))["features"]:
                if f["properties"]["sd"] in SDS:
                    yield f["properties"]["sd"], f


def upper_levels(inp):
    """Middle and secondary catchments with their headline numbers, for the "feeds into" list of each elementary one."""
    upper = {}
    for lv in ("middle", "secondary"):
        upper[lv] = []
        for f in [f for path in [BUILD / "levels" / f"{lv}.geojson"] + sorted((BUILD / "levels").glob(f"{lv}.*.geojson")) for f in json.load(open(path))["features"]]:
            pp = f["properties"]; G = shape(f["geometry"]).buffer(0)
            if lv == "secondary":
                r2 = inp.sec.get(pp.get("school_id"))
                nums = {"assess": num(r2["assess_pct"]), "exceeding": num(r2["extending"]), "meeting": num(r2["proficient"])} if r2 else {}
            else:
                r2 = inp.sp.get(pp.get("school_id"))
                nums = {"median": num(r2["all_p50"]), "exceeding": num(r2["all_exceeding"]), "meeting": num(r2["all_meeting_or_exceeding"])} if r2 else {}
            pr = inp.programs(pp["sd"], pp["school"]) if lv == "secondary" else []
            upper[lv].append((G, {"school": pp["school"], "slug": page_slug(pp["sd"], pp["school"]), "quality": pp["quality"], **nums,
                                  **({"programs": pr} if pr else {})}))
    shapely.prepare([G for lst in upper.values() for G, _ in lst])
    return upper


def feeds(g, upper):
    """Which middle / secondary catchments an elementary catchment feeds (>= 5% of its area), largest share first."""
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


def search_plan(g, p, sd, inp):
    """Zealty search plan: one entry per municipality region the catchment overlaps (> 3% of its area), with the
    neighbourhoods near it and, where they hug the catchment, postal FSAs."""
    plan = {}
    for name, mg in inp.munis:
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
            near = [c for c in codes if any(buf.contains(pt) for _, pt in inp.hoods.get(c, []))]
            codes = near or [min(codes, key=lambda c: min((part.distance(pt) for _, pt in inp.hoods.get(c, [])), default=9))]
        for c in codes:
            plan[c] = unary_union([plan[c], part]) if c in plan else part
    if not plan:
        plan[DEFAULT_REGION.get(sd) or inp.reg[sd]["name"]] = g
    search = []
    for rg, part in plan.items():
        areas = []
        if rg in BUFFER_M:
            buf = part.buffer(BUFFER_M[rg] * DEG)
            areas = sorted(nm for nm, pt in inp.hoods.get(rg, []) if buf.contains(pt))
            if not areas:  # nothing near: take the nearest two neighbourhoods
                areas = sorted(nm for nm, pt in sorted(inp.hoods.get(rg, []), key=lambda h: part.distance(h[1]))[:2])
        entry = {"region": rg, "areas": areas}
        # Postal FSAs narrow the search further (Zealty ANDs postalCode with areaNames). Only worth the extra
        # calls where the FSAs hug the catchment; big suburban FSAs (e.g. V4N) add nothing.
        hit = [(c, fg) for c, fg in inp.fsas if fg.intersects(part) and fg.intersection(part).area > 0.03 * part.area]
        if hit and (len(hit) <= 4 and part.area / inp.fsa_union_area(tuple(c for c, _ in hit)) >= FSA_MIN_SHARE
                    or not areas and len(hit) <= 6):  # no located neighbourhoods: postal areas are the only narrowing
            entry["fsa"] = sorted(c for c, _ in hit)
        search.append(entry)
    return search


def student_stats(p, level, inp):
    """FSA (elementary/middle) or graduation-assessment (secondary) numbers, growth and value-added."""
    sid = p.get("school_id")
    s = inp.sp.get(sid) if level != "secondary" else None
    st = None
    if level == "secondary" and inp.sec.get(sid):
        r2 = inp.sec[sid]
        st = {"p50": num(r2["assess_pct"]), "exceeding": num(r2["extending"]), "meeting_or_exceeding": num(r2["proficient"]),
              "writers": int(r2["writers"]), "kind": "grad"}
    if s:
        st = {k: num(s[f"all_{k}"]) for k in ("p20", "p50", "p80", "mean", "exceeding", "meeting_or_exceeding")}
        st.update({f"{k}_ci": [num(s[f"all_{k}_lo90"]), num(s[f"all_{k}_hi90"])]
                   for k in ("p20", "p50", "p80", "exceeding", "meeting_or_exceeding")})
        st.update(nonpart=num(s["nonpart_rate"]), years=int(s["years"]), writers=int(s["writer_tests"]), flags=s["flags"])
    gr = inp.growth.get(sid) if level != "secondary" else None
    if gr and st is not None:
        fl = inp.flags.get(sid) or {}
        st.update(growth=r1(gr["mgp"]), growth_num=r1(gr.get("mgn")), growth_lit=r1(gr.get("mgl")),
                  va=r1(gr.get("pc")), va_lo=r1(gr.get("lo")), va_hi=r1(gr.get("hi")),
                  va_call="top" if gr.get("st") else "bottom" if gr.get("sb") else None,
                  growth_size=round(float(fl["size_change"]), 2) if fl.get("size_change") else None,
                  **({"growth_flag": fl["flag"]} if fl.get("flag") else {}))
    return st


def level_cuts(level, inp):
    """Colour-scale cut points per measure; % metrics cut at the BC school distribution, bottom half one colour."""
    qs = [50, 60, 70, 80, 90, 95]
    if level == "secondary":
        vals = list(inp.sec.values())
        cuts = {"median": [50, 60, 70, 80, 90, 95], "fraser": [50, 60, 70, 80, 90, 95],
                "exceeding": [round(float(v)) for v in np.percentile([float(r["extending"]) for r in vals if r["extending"]], qs)],
                "meeting": [round(float(v)) for v in np.percentile([float(r["proficient"]) for r in vals if r["proficient"]], qs)]}
    else:
        allsp = list(inp.sp.values())
        cuts = {"median": [50, 55, 60, 65, 70, 80], "fraser": [50, 60, 70, 80, 90, 95],
                "exceeding": [round(float(v)) for v in np.percentile([float(r["all_exceeding"]) for r in allsp if r["all_exceeding"]], qs)],
                "meeting": [round(float(v)) for v in np.percentile([float(r["all_meeting_or_exceeding"]) for r in allsp if r["all_meeting_or_exceeding"]], qs)]}
    cuts["growth"] = [50, 60, 70, 80, 90, 95]
    return cuts


class EdgeCache:
    """Boundary-street labels per catchment geometry (the slow part of the build), kept in data/build/cache/edges.json
    between builds. Keyed by the geometry's WKB hash; the whole cache is dropped when boundary_streets.py or the road
    data change."""
    PATH = CACHE / "edges.json"

    def __init__(self):
        h = hashlib.sha256((ROOT / "scripts" / "boundary_streets.py").read_bytes())
        h.update((CACHE / "roads.sources.json").read_bytes())  # written by the road cache (load_roads)
        self.ctx = h.hexdigest()
        old = json.load(open(self.PATH)) if self.PATH.exists() else {}
        self.edges = old.get("edges", {}) if old.get("ctx") == self.ctx else {}
        self.used, self.hits = set(), 0

    def save(self):
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = self.PATH.with_suffix(".tmp")
        json.dump({"ctx": self.ctx, "edges": {k: v for k, v in self.edges.items() if k in self.used}}, open(tmp, "w"))
        tmp.replace(self.PATH)


def geom_key(g):
    return hashlib.sha256(g.wkb).hexdigest()


def catchment(sd, f, level, inp, upper, edges=None):
    """The app feature for one catchment, or None for a tiny unnamed remnant. edges: cached labels for this geometry."""
    from boundary_streets import edges_for
    p, g = f["properties"], shape(f["geometry"])
    if not g.is_valid:
        g = g.buffer(0)  # a traced outline can self-touch after simplifying
    if not p.get("school_id") and g.area < 0.05e6 * DEG * DEG:
        return None
    reg = inp.reg[sd]
    quality = p["quality"] if p["quality"] in QUALITIES else "approximate"
    basis = {"basis": "locator"} if p["quality"] == "located" else {}   # drawn from School Locator answers: approximate, but not nearest-school
    # snap to a 1e-5° grid (~1 m): valid by construction, unlike plain rounding
    geom = json.loads(json.dumps(mapping(set_precision(shape(f["geometry"]).buffer(0), 1e-5))))
    progs = inp.programs(sd, p["school"]) if level == "secondary" else []
    return {"type": "Feature", "geometry": geom, "properties": {
        "key": str(p["key"]), "sd": sd, "district": reg["name"], "quality": quality,
        "school": p["school"], "lat": p.get("lat"), "lon": p.get("lon"),
        "fraser": {"rank": p.get("rank"), "pct": p.get("pct"), "rating": p.get("rating")},
        "students": student_stats(p, level, inp), "note": p.get("note"), "locator": reg.get("locator"),
        **({"programs": progs} if progs else {}), **basis,
        "search": search_plan(g, p, sd, inp), "edges": edges if edges is not None else edges_for(g, inp.roads),
        **({"k7": True} if p.get("k7") else {}),
        **({"feeds": feeds(g, upper)} if level == "elementary" else {})}}


_CTX = None  # (inputs, upper levels, edge cache): set before the worker processes fork, so they share it


def _work(job):
    sd, f, level = job
    inp, upper, cache = _CTX
    g = shape(f["geometry"])
    if not g.is_valid:
        g = g.buffer(0)  # the geometry catchment() labels
    k = geom_key(g)
    feat = catchment(sd, f, level, inp, upper, cache.edges.get(k))
    return k, feat


def main():
    global _CTX
    t0 = time.time()
    inp = Inputs()
    reg = inp.reg
    OUT.mkdir(parents=True, exist_ok=True)
    upper = upper_levels(inp)
    cache = EdgeCache()
    _CTX = (inp, upper, cache)
    jobs = [(sd, f, level) for level in LV for sd, f in sources(level, reg)]
    cached = set(cache.edges)
    t1 = time.time()
    n = int(os.environ.get("BUILD_PROCS", os.cpu_count() or 1))
    if n > 1:
        with multiprocessing.get_context("fork").Pool(n) as pool:
            done = pool.map(_work, jobs, chunksize=4)
    else:
        done = [_work(j) for j in jobs]
    hits = 0
    for k, feat in done:
        cache.used.add(k)
        if feat is not None:
            hits += k in cached
            cache.edges.setdefault(k, feat["properties"]["edges"])
    cache.save()
    print(f"{len(jobs)} catchments in {time.time() - t1:.0f} s on {n} processes ({hits} street labels from the cache); "
          f"inputs {t1 - t0:.0f} s")
    by_level, cuts_all, srcs_all = {}, {}, {}
    for level in LV:
        feats, stats = [], {}
        for (sd, f, lv), (k, feat) in zip(jobs, done):
            if lv != level or feat is None:
                continue
            q = feat["properties"]["quality"]
            stats[q] = stats.get(q, 0) + 1
            feats.append(feat)
        srcs = {str(sd): reg[sd].get("attribution") or inp.prov_src.get(sd) or ("Approximate: nearest-school areas from BC school locations"
                                                         if reg[sd]["quality"] == "none" else reg[sd].get("source"))
                for sd in SDS}
        mark_shared(feats)
        cuts = level_cuts(level, inp)
        by_level[level] = feats; cuts_all[level] = cuts; srcs_all.update(srcs)
        print(level, len(feats), "catchments", stats, "cuts", cuts)
    write_layout(by_level, cuts_all, srcs_all, reg, inp.sls)


def mark_shared(feats):
    """Catchments a district draws as one shared area for several schools (Central Okanagan gives six Rutland
    elementaries one polygon; Glenrosa and Helen Gorman share another): each gets "shared" = the other schools, so the
    card can say the district places students among them. Drawn (non-approximate) areas only, and only areas that
    are (nearly) the same shape: a big area that merely overlaps smaller ones (Burnaby's French immersion) is not one.""" 
    by_sd = defaultdict(list)
    for f in feats:
        if f["properties"]["quality"] != "approximate":
            by_sd[f["properties"]["sd"]].append((f, valid(shape(f["geometry"]))))
    for items in by_sd.values():
        tree = shapely.STRtree([g for _, g in items])
        for i, (f, g) in enumerate(items):
            for j in tree.query(g):
                if j == i:
                    continue
                f2, g2 = items[j]
                if f2["properties"]["school"] != f["properties"]["school"] and \
                        g.intersection(g2).area > 0.9 * max(g.area, g2.area):
                    f["properties"].setdefault("shared", []).append(f2["properties"]["school"])
        for f, _ in items:
            if "shared" in f["properties"]:
                f["properties"]["shared"] = sorted(set(f["properties"]["shared"]))


def write_layout(by_level, cuts_all, srcs, reg, sls):
    """Province-scale layout: a small index, one file per district per level, one basemap bundle per region.
    index.json            districts (bbox, region, middle model), regions, school search list, cuts, sources
    d/<e|m|s|f>/<sd>.json catchments for one district at one level; geometry packed: {"t": "P"|"M", "d": rings as
                          [x0, y0, dx, dy, ...] integers in 1e-5 degrees} (decoded in the page; exact)
    r/<region>/base.json  basemap bundle (coordinates packed the same way); r/<region>/t/<I_J>.json 2x2 bundles of
                          detail tiles {"<i_j>": tile} with I = i // 2, J = j // 2; r/<region>/streets.json
    r/<town>.json         small regions: basemap and detail tiles in one file; r/packed_streets.json their streets
    overview.json         coarse BC land + district outlines for zoomed-out views"""
    for old in ("catchments.json", "catchments_middle.json", "catchments_secondary.json", "basemap.json", "streets.json"):
        (OUT / old).unlink(missing_ok=True)
    for d in ("tiles", "d", "r"):
        if (OUT / d).exists():
            shutil.rmtree(OUT / d)
    regions = load_yaml(ROOT / "registry" / "regions.yaml")
    dgeo = {int(p["SCHOOL_DISTRICT_NUMBER"]): {"properties": p, "geom": g} for p, g in bc_districts()}
    districts, schools = {}, []
    for level, feats in by_level.items():
        per = {}
        for f in feats:
            per.setdefault(f["properties"]["sd"], []).append(f)
        for sd, fs in per.items():
            dump_json({"type": "FeatureCollection", "features": [{**f, "geometry": pack_geometry(f["geometry"])} for f in fs]},
                      OUT / "d" / LV[level] / f"{sd}.json")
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
        c = dgeo[sd]["geom"].buffer(0).representative_point() if sd in dgeo else None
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
            tiles = {q.stem: pack_tile(json.load(open(q))) for q in sorted(td.glob("*.json"))} if td.exists() else {}
            (OUT / "r").mkdir(parents=True, exist_ok=True)
            dump_json({"base": pack_base(bm), "t": tiles}, OUT / "r" / f"{tag}.json")
            if (BUILD / f"streets_{tag}.json").exists():
                packed_streets[tag] = json.load(open(BUILD / f"streets_{tag}.json"))
            reg_out.append({"id": tag, "name": r["name"], "bbox": r["bbox"], "tile": bm.get("tile"), "tiles": list(tiles), "pack": 1})
            continue
        dst = OUT / "r" / tag
        dst.mkdir(parents=True, exist_ok=True)
        dump_json(pack_base(bm), dst / "base.json")
        bundles = {}
        for q in sorted((BUILD / f"basemap_{tag}_tiles").glob("*.json")):
            i, j = map(int, q.stem.split("_"))
            bundles.setdefault(f"{i // TILE_BUNDLE}_{j // TILE_BUNDLE}", {})[q.stem] = pack_tile(json.load(open(q)))
        for b, ts in bundles.items():
            dump_json(ts, dst / "t" / f"{b}.json")
        if (BUILD / f"streets_{tag}.json").exists():
            shutil.copy(BUILD / f"streets_{tag}.json", dst / "streets.json")
        reg_out.append({"id": tag, "name": r["name"], "bbox": r["bbox"], "tile": bm.get("tile"), "tiles": bm.get("tiles", []),
                        "tb": TILE_BUNDLE})
    if packed_streets:
        dump_json(packed_streets, OUT / "r" / "packed_streets.json")
    # coarse overview: each district outline, simplified (~500 m), for zoomed-out views
    ov = []
    land_p = BUILD / "bc_land.json"  # BC outline minus the Freshwater Atlas bays & channels: keeps the overview off the sea
    LAND = valid(shape(json.load(open(land_p))["geometry"])).simplify(0.006) if land_p.exists() else None
    for sd, f in sorted(dgeo.items()):
        g = f["geom"].buffer(0)
        g = (g.intersection(LAND) if LAND is not None else g).simplify(0.012)
        parts = [q for q in getattr(g, "geoms", [g]) if q.geom_type == "Polygon" and q.area > 0.0004]  # drop islets < ~3 km²
        g = unary_union(parts) if parts else g
        ov.append({"type": "Feature", "properties": {"sd": sd, "name": f["properties"].get("SCHOOL_DISTRICT_NAME", ""), "on": sd in districts},
                   "geometry": json.loads(json.dumps(mapping(g)), parse_float=lambda v: round(float(v), 3))})
    # land outside BC, painted neutral so the map background can be sea-blue everywhere: USA (south of 49, plus the
    # Olympic Peninsula), Alberta (east of the BC border), Yukon/NWT (north of 60). Cut by BC's own outline.
    from shapely.geometry import box as _box
    bc = unary_union([f["geom"].buffer(0) for f in dgeo.values()]).buffer(0.01)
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
