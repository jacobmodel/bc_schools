"""Schools BC's school register lists without a location (mostly new schools) are dropped by fetch_schools.py.
Place them: registry/school_locations.csv first (hand-checked points, e.g. read off a district's own map), else the
BC Address Geocoder on the register's street address (score >= 90). PO-box addresses cannot be geocoded.
Appends the placed schools to data/build/schools_bcgw.json (run after fetch_schools.py, before match_schools.py)."""
import csv, json, sys
from pathlib import Path
from geocode import geocode

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "data" / "build"
raw = json.load(open(ROOT / "data/raw/bcgw/schools_raw.json"))["features"]
rows = json.load(open(BUILD / "schools_bcgw.json"))
have = {r["id"] for r in rows}
manual = {r["school"]: r for r in csv.DictReader(open(ROOT / "registry" / "school_locations.csv", encoding="utf-8"))}
added, failed = [], []
for f in raw:
    p = f["properties"]
    if p["SOURCE_DATA_ID"] in have or f.get("geometry") or (p.get("LATITUDE") and p.get("LONGITUDE")):
        continue
    if p["SCHOOL_CATEGORY"] != "Public School":
        continue
    nm = p["OCCUPANT_NAME"]
    if nm in manual:
        lat, lon, how = float(manual[nm]["lat"]), float(manual[nm]["lon"]), manual[nm]["source"]
    else:
        g = geocode(p["PHYSICAL_ADDRESS"] or "")
        if g["status"] != "ok":
            failed.append(f"SD{p['DISTRICT_NUMBER']} {nm} ({p['PHYSICAL_ADDRESS']}): {g['status']}")
            continue
        lat, lon, how = g["lat"], g["lon"], f"geocoded: {g['full']} (score {g['score']})"
    rows.append({"id": p["SOURCE_DATA_ID"], "name": nm, "locality": p["LOCALITY"], "address": p["PHYSICAL_ADDRESS"],
                 "sd": int(p["DISTRICT_NUMBER"]) if p["DISTRICT_NUMBER"] else None, "district": p["DISTRICT_NAME"],
                 "category": p["SCHOOL_CATEGORY"], "level": p["SCHOOL_EDUCATION_LEVEL"], "facility": p["FACILITY_TYPE"],
                 "efi": p["EARLY_FRENCH_IMMERSION_OFFERED"] == "YES", "francophone": p["FRANCOPHONE_PROGRAM_OFFERED"] == "YES",
                 "url": p["WEBSITE_URL"], "lat": round(lat, 6), "lon": round(lon, 6), "located": how})
    added.append(f"SD{p['DISTRICT_NUMBER']} {nm}: {how}")
# a hand-checked point also corrects a school the register places wrongly (e.g. Mountain View, Nanaimo: ~13 km off)
moved = []
for r in rows:
    m = manual.get(r.get("name"))
    if m and str(r.get("sd")) == str(int(m["sd"])) and (abs(r["lat"] - float(m["lat"])) > 1e-4 or abs(r["lon"] - float(m["lon"])) > 1e-4):
        r["lat"], r["lon"], r["located"] = float(m["lat"]), float(m["lon"]), m["source"]; moved.append(r["name"])
if moved:
    print("moved to hand-checked points:", ", ".join(moved), file=sys.stderr)
json.dump(rows, open(BUILD / "schools_bcgw.json", "w"), ensure_ascii=False)
print(f"placed {len(added)} schools the register lists without a location:", *added, sep="\n  ", file=sys.stderr)
if failed:
    print(f"could not place {len(failed)}:", *failed, sep="\n  ", file=sys.stderr)
