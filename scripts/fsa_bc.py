"""All British Columbia forward sortation areas (postal codes starting with V) from the Statistics Canada 2021
boundary file (data/raw/fsa/shp/lfsa000b21a_e) -> data/raw/fsa/fsa_bc.geojson (EPSG:4326, simplified ~20 m)."""
import json
import shapefile
from pyproj import Transformer
from shapely.geometry import shape, mapping
from shapely.ops import transform
from common import RAW

def main():
    r = shapefile.Reader(str(RAW / "fsa" / "shp" / "lfsa000b21a_e" / "lfsa000b21a_e.shp"), encoding="latin-1")
    t = Transformer.from_crs(3347, 4326, always_xy=True).transform
    names = [f[0] for f in r.fields[1:]]
    feats = []
    for sr in r.iterShapeRecords():
        rec = dict(zip(names, sr.record))
        code = rec.get("CFSAUID") or rec.get("FSA") or ""
        if not code.startswith("V"):
            continue
        g = transform(t, shape(sr.shape.__geo_interface__)).simplify(0.0002, preserve_topology=True)
        feats.append({"type": "Feature", "properties": {"fsa": code}, "geometry": mapping(g)})
    json.dump({"type": "FeatureCollection", "features": feats}, open(RAW / "fsa" / "fsa_bc.geojson", "w"))
    print(len(feats), "BC FSAs")

if __name__ == "__main__":
    main()
