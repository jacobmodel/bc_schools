"""Shared helpers for the bc-catchments pipeline."""
import json, math, os, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
BUILD = ROOT / "data" / "build"
PRIVATE = ROOT / "data" / "private"
UA = "bc-catchments-pipeline/0.1 (personal research)"
N_FRASER = 1032  # schools ranked in the 2026 elementary report card


def http_get(url, timeout=90, retries=3):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # network hiccup: back off and retry
            last = e
            time.sleep(2 * (i + 1))
    raise last


def wfs_url(type_name, **params):
    q = {"service": "WFS", "version": "2.0.0", "request": "GetFeature",
         "typeNames": type_name, "outputFormat": "application/json",
         "srsName": "EPSG:4326"}
    q.update({k: str(v) for k, v in params.items()})
    return "https://openmaps.gov.bc.ca/geo/pub/wfs?" + urllib.parse.urlencode(q)


def percentile(rank, n=N_FRASER):
    """Provincial percentile from a Fraser rank (1 = best). Returned unfloored; UI floors."""
    if rank in (None, ""):
        return None
    return 100.0 * (n - int(rank)) / (n - 1)


def load_yaml(path):
    import yaml
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def dump_json(obj, path, compact=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)


# Local metric approximations (good to <0.5% across a district).
def metres_per_deg(lat):
    return 111_320.0 * math.cos(math.radians(lat)), 110_574.0


def to_local_m(geom, lat0):
    """Project a shapely geometry to a local equirectangular metric frame."""
    from shapely.ops import transform
    kx, ky = metres_per_deg(lat0)
    return transform(lambda x, y, z=None: (x * kx, y * ky), geom)


def valid(g):
    """g itself when already valid, else g.buffer(0). buffer(0) on a large valid polygon is a slow no-op
    (about 20 s on bc_land.json), so only repair what needs it."""
    return g if g.is_valid else g.buffer(0)
