"""BCGW WFS → data/raw/bcgw/*.json → data/build/schools_bcgw.json + districts.geojson.

Pages through the whole province with startIndex/count. Run: python scripts/fetch_schools.py
"""
import json, sys
from shapely.geometry import shape, mapping
from common import RAW, BUILD, http_get, wfs_url, dump_json

SCHOOLS = "pub:WHSE_IMAGERY_AND_BASE_MAPS.GSR_SCHOOLS_K_TO_12_SVW"
DISTRICTS = "pub:WHSE_TANTALIS.TA_SCHOOL_DISTRICTS_SVW"  # looked up in the BC Data Catalogue


def fetch_all(type_name, page=1000, **extra):
    feats, start = [], 0
    while True:
        d = json.loads(http_get(wfs_url(type_name, count=page, startIndex=start, **extra)))
        got = d.get("features", [])
        feats += got
        print(f"  {type_name}: +{len(got)} (total {len(feats)})", file=sys.stderr)
        if len(got) < page:
            return feats
        start += page


def main():
    out = RAW / "bcgw"
    out.mkdir(parents=True, exist_ok=True)
    schools = fetch_all(SCHOOLS, sortBy="SEQUENCE_ID")
    dump_json({"type": "FeatureCollection", "features": schools}, out / "schools_raw.json")
    rows = []
    for f in schools:
        p = f["properties"]
        if f.get("geometry"):
            lon, lat = f["geometry"]["coordinates"][:2]
        elif p.get("LATITUDE") and p.get("LONGITUDE"):
            lat, lon = p["LATITUDE"], p["LONGITUDE"]
        else:
            continue  # no location at all (rare): can't be mapped
        rows.append({
            "id": p["SOURCE_DATA_ID"], "name": p["OCCUPANT_NAME"], "locality": p["LOCALITY"],
            "address": p["PHYSICAL_ADDRESS"], "sd": int(p["DISTRICT_NUMBER"]) if p["DISTRICT_NUMBER"] else None,
            "district": p["DISTRICT_NAME"], "category": p["SCHOOL_CATEGORY"],
            "level": p["SCHOOL_EDUCATION_LEVEL"], "facility": p["FACILITY_TYPE"],
            "efi": p["EARLY_FRENCH_IMMERSION_OFFERED"] == "YES",
            "francophone": p["FRANCOPHONE_PROGRAM_OFFERED"] == "YES",
            "url": p["WEBSITE_URL"], "lat": round(lat, 6), "lon": round(lon, 6),
        })
    dump_json(rows, BUILD / "schools_bcgw.json")
    print(f"schools: {len(rows)}", file=sys.stderr)

    dists = fetch_all(DISTRICTS, page=100, sortBy="SCHOOL_DISTRICT_NUMBER")
    dump_json({"type": "FeatureCollection", "features": dists}, out / "districts_raw.json")
    feats = []
    for f in dists:
        p = f["properties"]
        g = shape(f["geometry"]).buffer(0).simplify(0.002, preserve_topology=True)  # ~150 m, picker only
        feats.append({"type": "Feature", "properties": {
            "sd": int(p["SCHOOL_DISTRICT_NUMBER"]), "name": p["SCHOOL_DISTRICT_NAME"].title()},
            "geometry": json.loads(json.dumps(mapping(g)), parse_float=lambda s: round(float(s), 4))})
    feats.sort(key=lambda f: f["properties"]["sd"])
    dump_json({"type": "FeatureCollection", "features": feats}, BUILD / "districts.geojson")
    print(f"districts: {len(feats)}", file=sys.stderr)


if __name__ == "__main__":
    main()
