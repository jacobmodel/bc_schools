"""Per-district settings for the School Locator scripts (locator_map.py, locator_blocks.py, locator_cv.py).

city      the municipality name the geocoder is given with each answered address
district  how the map's note names the district
muni      limit the land to this municipality (basemap municipalities.json), e.g. a district that also covers
          places mapped some other way (West Vancouver: Bowen Island and Lions Bay are their own one-school areas)
drop/add  catchment schools by name, beyond province.schools(sd, "elementary"): French immersion schools with no
          catchment of their own out, a program school that has one in
rivers    False: keep river channels in the land (West Vancouver: the Capilano River would cut off Park Royal and
          the land east of it, which the district serves)
aliases   locator names that differ from the register's, e.g. a school renamed since
prior     an earlier map (geojson, key field "key"): its keys label the output, and features named in `keep` are
          copied into it unchanged; `prior_weight` > 0 makes it a weak vote in the block search
"""
from common import ROOT
import json
from pathlib import Path
from shapely.geometry import shape, box, Point
from shapely.ops import unary_union


DISTRICTS = {
    40: dict(city="New Westminster", district="New Westminster School District",
             prior="data/raw/40/lrfp2023/prior_elementary_2023.geojson",   # the district's 2023 map (Long Range Facilities Plan)
             keys={k: k for k in ("Connaught Heights Elementary", "Lord Tweedsmuir Elementary", "Lord Kelvin Elementary",
                                  "Herbert Spencer Elementary", "F W Howay Elementary", "Skwo:wech",
                                  "Ecole Qayqayt Elementary", "Queen Elizabeth Elementary")},
             prior_cut=True, split_answers=True, prior_weight=0,   # its lines cut blocks; no vote (locator_cv.py: 95.9% held out vs 91.6%)
             note="Drawn from New Westminster School District's School Locator answers for {n} addresses, one city block at a "
                  "time, so lines follow streets; block edges also follow the district's 2023 catchment map. Confirm with the "
                  "district's School Locator."),
    37: dict(city="Delta", district="the Delta School District"),
    # split_answers: Burke Mountain, Westwood Plateau and Anmore are cul-de-sac country, so the streets leave one
    # 625 km2 "block" holding 121 answers for 11 schools; splitting units between answered addresses fixes it
    # (held-out 54% -> 65%, in-sample 84% -> 100%; locator_cv.py, December 2026)
    43: dict(city="Coquitlam", district="Coquitlam School District", multi_city=True, split_answers=True,
         smooth=0.5, clip_settled=60,   # areas clipped to settled land (+60 m): no straight lines across the mountains
   # street-frontage majority filter: fewer one-block notches; leave-one-street-out 77.6% -> 79.0%
             aliases={"Central Community Elementary": "Central Elementary",
                  # new school, not in BC's register yet: its families go on to Terry Fox for Grades 11-12
                  "Burke Mountain Secondary": "Terry Fox Secondary"}),   # also Port Coquitlam, Port Moody, Anmore, Belcarra
    45: dict(city="West Vancouver", district="West Vancouver Schools", muni="West Vancouver",
             aliases={"Gleneagles Ch`axay Elementary": "Gleneagles Elementary"},   # renamed; the register still has the old name
             drop={"Ecole Cedardale", "Ecole Pauline Johnson Elementary", "Bowen Island Community School", "Lions Bay School"},
             add={"Eagle Harbour Montessori"},
             prior="data/raw/45/wv_catchments.geojson",            # the 2018 trace refit to roads, before any answers
             keys={"Caulfeild Elementary": "CAULFEILD", "Chartwell Elementary": "CHARTWELL", "Cypress Park Primary": "CYPRESS PARK",
                   "Eagle Harbour Montessori": "EAGLE HARBOUR", "Gleneagles Elementary": "GLENEAGLES",
                   "Hollyburn Elementary": "HOLLYBURN", "Irwin Park Elementary": "IRWIN PARK", "Ridgeview Elementary": "RIDGEVIEW",
                   "West Bay Elementary": "WEST BAY", "Westcot Elementary": "WESTCOT"},
             keep=("BOWEN ISLAND COMMUNITY", "LIONS BAY"),
             out_extra="data/raw/45/wv_catchments.geojson",          # where the kept features come from
             prior_cut=True, split_answers=True, prior_weight=16, rivers=False,
             note="Drawn from West Vancouver Schools' School Locator answers for {n} addresses, one city block at a time, so "
                  "lines follow streets; away from the answers, the district's ~2018 boundary map decides. Confirm with the "
                  "district's School Locator."),   # chosen by leave-one-street-out (locator_cv.py)
}


def cfg(sd):
    return DISTRICTS.get(sd, {})


def catchment_schools(sd, level="elementary"):
    import province
    c = cfg(sd)
    if level != "elementary":   # drop/add lists are for the elementary map
        return province.schools(sd, level)
    out = [s for s in province.schools(sd, "elementary") if s["name"] not in c.get("drop", ())]
    have = {s["name"] for s in out}
    out += [s for s in province.SCHOOLS if s["sd"] == sd and s["name"] in c.get("add", ()) and s["name"] not in have]
    return out


def all_public(sd):
    import province
    return [s for s in province.SCHOOLS if s["sd"] == sd and s["category"] == "Public School"]


def region(sd):
    """The basemap region (registry/regions.yaml) whose box holds most of the district's catchment schools and has roads."""
    from common import load_yaml
    regs = [r for r in load_yaml(ROOT / "registry" / "regions.yaml") if (ROOT / "data/raw/basemap" / r["id"] / "roads.json").exists()]
    pts = [Point(s["lon"], s["lat"]) for s in catchment_schools(sd)]
    return max(regs, key=lambda r: sum(box(*r["bbox"]).contains(p) for p in pts))["id"]


def land_ll(sd):
    """The district's land in lon/lat: district polygon, the land mask, minus rivers (and limited to `muni` if set)."""
    import province
    reg = region(sd)
    ll = province.district_geom(sd).intersection(province.land_mask())
    m = cfg(sd).get("muni")
    if m:
        ll = ll.intersection(unary_union([shape(f["geometry"]) for f in json.load(open(ROOT / f"data/raw/basemap/{reg}/municipalities.json"))["features"]
                                          if f["properties"].get("ADMIN_AREA_ABBREVIATION") == m]).buffer(0))
    if cfg(sd).get("rivers") is False:
        return ll
    rivers = [shape(f["geometry"]) for f in json.load(open(ROOT / f"data/raw/basemap/{reg}/rivers.json"))["features"]]
    return ll.difference(unary_union([r for r in rivers if r.intersects(ll)]).buffer(0))   # rivers are not catchment lines
