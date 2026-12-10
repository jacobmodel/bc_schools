"""Fetch BC open-data vector layers (roads, coastline, lakes, rivers, parks, place names) for a bbox.
Used to draw a basemap inside artifacts, where remote tiles are blocked.
Licence: Open Government Licence - British Columbia.
Usage: python3 scripts/fetch_basemap_vectors.py 49.27 -123.33 49.43 -122.89 northshore"""
import json, sys
from common import RAW, http_get, wfs_url

LAYERS = {
    "roads": ("pub:WHSE_BASEMAPPING.DRA_DGTL_ROAD_ATLAS_MPAR_SP",
              None, "DIGITAL_ROAD_ATLAS_LINE_ID", "ROAD_CLASS,ROAD_NAME_FULL,GEOMETRY"),
    "coast": ("pub:WHSE_BASEMAPPING.FWA_COASTLINES_SP", None, "LINEAR_FEATURE_ID", None),
    "lakes": ("pub:WHSE_BASEMAPPING.FWA_LAKES_POLY", None, "WATERBODY_POLY_ID", None),
    "rivers": ("pub:WHSE_BASEMAPPING.FWA_RIVERS_POLY", None, "WATERBODY_POLY_ID", None),
    "parks": ("pub:WHSE_TANTALIS.TA_PARK_ECORES_PA_SVW", None, "ADMIN_AREA_SID", None),
    "municipalities": ("pub:WHSE_LEGAL_ADMIN_BOUNDARIES.ABMS_MUNICIPALITIES_SP", None, "LGL_ADMIN_AREA_ID", None),
    "names": ("pub:WHSE_BASEMAPPING.GNS_GEOGRAPHICAL_NAMES_SP",
              None, "GEOGRAPHICAL_NAMES_ID", "GEOGRAPHICAL_NAME,FEATURE_TYPE,FEATURE_CATEGORY,GEOMETRY"),
}


def main(s, w, n, e, tag):
    out = RAW / "basemap" / tag
    out.mkdir(parents=True, exist_ok=True)
    for key, (layer, cql, sort, props) in LAYERS.items():
        geomcol = "SHAPE" if key in ("parks", "municipalities") else "GEOMETRY"
        flt = f"BBOX({geomcol},{w},{s},{e},{n},'CRS:84')"
        if cql:
            flt += f" AND {cql}"
        feats, start = [], 0
        while True:
            extra = {"cql_filter": flt, "count": 5000, "startIndex": start, "sortBy": sort}
            if props:
                extra["propertyName"] = props
            d = json.loads(http_get(wfs_url(layer, **extra), timeout=180))
            got = d.get("features", [])
            feats += got
            if len(got) < 5000:
                break
            start += 5000
        print(key, len(feats), file=sys.stderr)
        json.dump({"type": "FeatureCollection", "features": feats}, open(out / f"{key}.json", "w"))


if __name__ == "__main__":
    a = sys.argv[1:]
    main(float(a[0]), float(a[1]), float(a[2]), float(a[3]), a[4])
