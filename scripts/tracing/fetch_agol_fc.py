"""Download polygons from an ArcGIS Online feature collection (a web map layer or a Feature Collection item)
as GeoJSON (EPSG:4326). Public items only. Usage:
  python3 fetch_agol_fc.py <out.geojson> item <itemId>
  python3 fetch_agol_fc.py <out.geojson> webmap <webmapId> <layer title>"""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
import json, sys, urllib.request
from pyproj import Transformer

T = Transformer.from_crs(3857, 4326, always_xy=True)


def get(u):
    return json.load(urllib.request.urlopen(u, timeout=90))


def rings_to_geojson(rings):
    """Esri rings -> GeoJSON. Rings inside another ring are holes (by containment, not winding order)."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    ps = [Polygon([T.transform(x, y) for x, y in r]).buffer(0) for r in rings if len(r) >= 4]
    ps = sorted([p for p in ps if not p.is_empty], key=lambda p: -p.area)
    shells = []
    for p in ps:
        host = next((i for i, (sh, depth) in enumerate(shells) if sh.contains(p.representative_point())), None)
        depth = shells[host][1] + 1 if host is not None else 0
        shells.append((p, depth))
    out = None
    for p, depth in shells:  # even depth adds area, odd depth cuts a hole
        out = p if out is None else (out.union(p) if depth % 2 == 0 else out.difference(p))
    return out.__geo_interface__ if out is not None else {"type": "GeometryCollection", "geometries": []}


def main(out, kind, ident, title=None):
    if kind == "item":
        fc = get(f"https://www.arcgis.com/sharing/rest/content/items/{ident}/data?f=json")
    else:
        w = get(f"https://www.arcgis.com/sharing/rest/content/items/{ident}/data?f=json")
        fc = next(L["featureCollection"] for L in w["operationalLayers"] if L.get("title") == title)
    feats = []
    for lyr in fc["layers"]:
        for f in lyr["featureSet"]["features"]:
            g = f.get("geometry") or {}
            if "rings" in g:
                feats.append({"type": "Feature", "properties": f["attributes"], "geometry": rings_to_geojson(g["rings"])})
    json.dump({"type": "FeatureCollection", "features": feats}, open(out, "w"))
    print(out, len(feats), "polygons; fields:", list(feats[0]["properties"])[:12] if feats else None)


if __name__ == "__main__":
    main(*sys.argv[1:])
