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


# ---- projections -------------------------------------------------------------------------------------------------
_PROJ = {}


def proj(src, dst):
    """Coordinate transform function (x, y) -> (x, y) between two CRSs (EPSG codes or proj strings), lon/lat order."""
    k = (src, dst)
    if k not in _PROJ:
        from pyproj import Transformer
        _PROJ[k] = Transformer.from_crs(src, dst, always_xy=True).transform
    return _PROJ[k]


# ---- geometry ----------------------------------------------------------------------------------------------------
def polys(g):
    """Only the polygonal part of g, made valid; None if there is none."""
    from shapely.ops import unary_union
    from shapely.validation import make_valid
    g = make_valid(g)
    ps = [p for p in getattr(g, "geoms", [g]) if p.geom_type in ("Polygon", "MultiPolygon")]
    return unary_union(ps) if ps else None


# ---- GeoParquet caches of big, repeatedly parsed GeoJSON inputs ---------------------------------------------------
# The GeoJSON in data/raw stays the source; data/build/cache/*.parquet (not committed) is a GeoParquet 1.1 copy
# (WKB geometry + bbox covering column, rows in spatial order, small row groups) rebuilt whenever a source changes
# (size, mtime, then SHA-256). Geometry round-trips exactly (WKB keeps every double), and readers get the
# features back in source order, so every output stays byte-identical to reading the JSON.
CACHE = BUILD / "cache"
CACHE_FORMAT = 2  # bump when the cache layout changes


def _sources_state(paths, old):
    import hashlib
    state = {}
    for p in paths:
        st = p.stat()
        key = str(p.relative_to(ROOT))
        o = old.get(key)
        if o and o["size"] == st.st_size and o["mtime_ns"] == st.st_mtime_ns:
            state[key] = o
            continue
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for b in iter(lambda: f.read(1 << 22), b""):
                h.update(b)
        state[key] = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": h.hexdigest()}
    return state


def _write_geoparquet(rows, prop_types, dest):
    """rows: list of (source, seq, id, properties dict, shapely geometry or None)."""
    import numpy as np, pyarrow as pa, pyarrow.parquet as pq, shapely
    geoms = np.array([r[4] for r in rows], dtype=object)
    have = np.array([g is not None for g in geoms])
    b = np.full((len(rows), 4), np.nan)
    if have.any():
        b[have] = shapely.bounds(geoms[have])
    # spatial order: Morton code of the bbox's lower-left corner on a ~1 km grid
    cx = np.nan_to_num(np.floor((b[:, 0] + 140) * 100)).astype(np.int64)
    cy = np.nan_to_num(np.floor((b[:, 1] - 40) * 100)).astype(np.int64)
    def spread(v):
        v = v & 0xFFFF
        v = (v | (v << 8)) & 0x00FF00FF; v = (v | (v << 4)) & 0x0F0F0F0F
        v = (v | (v << 2)) & 0x33333333; v = (v | (v << 1)) & 0x55555555
        return v
    order = np.lexsort((np.arange(len(rows)), spread(cx) | (spread(cy) << 1)))
    cols = {"source": pa.array([rows[i][0] for i in order]), "seq": pa.array([rows[i][1] for i in order], pa.int64()),
            "id": pa.array([rows[i][2] for i in order], pa.string())}
    for k, t in prop_types.items():
        cols[k] = pa.array([rows[i][3].get(k) for i in order], t)
    keys = list(prop_types)  # a feature whose keys differ from the columns keeps its exact properties as JSON
    cols["props_json"] = pa.array([None if list(rows[i][3]) == keys else json.dumps(rows[i][3], ensure_ascii=False)
                                   for i in order], pa.string())
    cols["geometry"] = pa.array([None if g is None else shapely.to_wkb(g, output_dimension=3, include_srid=False)
                                 for g in geoms[order]], pa.binary())
    bo = b[order]
    cols["bbox"] = pa.StructArray.from_arrays([pa.array(bo[:, i]) for i in range(4)], ["xmin", "ymin", "xmax", "ymax"])
    types = sorted({g.geom_type for g in geoms[have]})
    geo = {"version": "1.1.0", "primary_column": "geometry", "columns": {"geometry": {
        "encoding": "WKB", "geometry_types": types, "bbox": [float(np.nanmin(b[:, 0])), float(np.nanmin(b[:, 1])),
                                                            float(np.nanmax(b[:, 2])), float(np.nanmax(b[:, 3]))] if have.any() else [],
        "covering": {"bbox": {k: ["bbox", k] for k in ("xmin", "ymin", "xmax", "ymax")}}}}}
    ext = {}  # each source's extent, so a reader of a few sources reads only the row groups around them
    for (src, *_), bb in zip(rows, b):
        if not np.isnan(bb[0]):
            e = ext.setdefault(src, [bb[0], bb[1], bb[2], bb[3]])
            e[:] = [min(e[0], bb[0]), min(e[1], bb[1]), max(e[2], bb[2]), max(e[3], bb[3])]
    t = pa.table(cols).replace_schema_metadata({"geo": json.dumps(geo), "source_extents": json.dumps(
        {k: [float(v) for v in e] for k, e in ext.items()})})
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    pq.write_table(t, tmp, row_group_size=16384, compression="zstd")
    tmp.replace(dest)


def geo_cache(name, paths, source_of=lambda p: p.parent.name):
    """GeoParquet cache over GeoJSON files `paths` (rebuilt when any changes). Returns its path."""
    paths = sorted(paths)
    dest, meta = CACHE / f"{name}.parquet", CACHE / f"{name}.sources.json"
    old = json.load(open(meta)) if meta.exists() and dest.exists() else {}
    state = {**_sources_state(paths, old), "format": CACHE_FORMAT}
    if state == old and dest.exists():
        return dest
    import pyarrow as pa
    from shapely.geometry import shape
    rows, types = [], {}
    for p in paths:
        with open(p, encoding="utf-8") as fh:
            fc = json.load(fh)
        for f in fc["features"]:
            props = f.get("properties") or {}
            for k, v in props.items():
                if v is not None and k not in types:
                    types[k] = pa.int64() if isinstance(v, int) and not isinstance(v, bool) else pa.float64() if isinstance(v, float) else pa.string() if isinstance(v, str) else None
            rows.append((source_of(p), len(rows), None if f.get("id") is None else str(f["id"]), props,
                         shape(f["geometry"]) if f.get("geometry") else None))
    types = {k: t for k, t in types.items() if t is not None and all(
        r[3].get(k) is None or (isinstance(r[3][k], int) and not isinstance(r[3][k], bool) if t == pa.int64() else
                                isinstance(r[3][k], float) if t == pa.float64() else isinstance(r[3][k], str)) for r in rows)}
    _write_geoparquet(rows, types, dest)
    meta.write_text(json.dumps(state, indent=1))
    return dest


def read_cache(path, sources=None, bbox=None, columns=None):
    """Features from a geo_cache file, in source order: list of {"source", "id", "properties", "geom"}.
    sources: only these source names; bbox (w, s, e, n): only features whose bbox meets it (row groups outside
    the box are skipped)."""
    import pyarrow.dataset as ds, pyarrow.compute as pc, pyarrow.parquet as pq, shapely
    d = ds.dataset(path, format="parquet")
    flt = None
    if sources is not None:
        flt = pc.field("source").isin(list(sources))
        if bbox is None:  # prune row groups to the sources' extent
            ext = json.loads(pq.read_schema(path).metadata[b"source_extents"])
            es = [ext[s] for s in sources if s in ext]
            if es:
                bbox = (min(e[0] for e in es), min(e[1] for e in es), max(e[2] for e in es), max(e[3] for e in es))
    if bbox is not None:
        w, s, e, n = bbox
        f2 = ((pc.field("bbox", "xmax") >= w) & (pc.field("bbox", "xmin") <= e) &
              (pc.field("bbox", "ymax") >= s) & (pc.field("bbox", "ymin") <= n))
        flt = f2 if flt is None else flt & f2
    t = d.to_table(filter=flt)
    t = t.sort_by("seq")  # seq numbers the features across the sorted source paths: source order
    names = [c for c in t.column_names if c not in ("source", "seq", "id", "props_json", "geometry", "bbox")]
    if columns is not None:
        names = [c for c in names if c in columns]
    src, ids, pj = t["source"].to_pylist(), t["id"].to_pylist(), t["props_json"].to_pylist()
    vals = [t[c].to_pylist() for c in names]
    geoms = shapely.from_wkb(t["geometry"].to_numpy(zero_copy_only=False))
    out = []
    for i in range(len(src)):
        props = json.loads(pj[i]) if pj[i] is not None else {c: v[i] for c, v in zip(names, vals)}
        out.append({"source": src[i], "id": ids[i], "properties": props, "geom": geoms[i]})
    return out


def road_features(tags=None, bbox=None):
    """BC Digital Road Atlas features of data/raw/basemap/<tag>/roads.json (all regions, or `tags`), in the order a
    loop over the sorted files would give them, through the GeoParquet cache. Each: {"source": tag, "id",
    "properties", "geom": shapely geometry or None}."""
    return read_cache(geo_cache("roads", (RAW / "basemap").glob("*/roads.json")), sources=tags, bbox=bbox)


def road_tags():
    return [p.parent.name for p in sorted((RAW / "basemap").glob("*/roads.json"))]


_DISTRICTS = None


def districts():
    """BCGW school district polygons (data/raw/bcgw/districts_raw.json): [(properties, geometry)] in file order."""
    global _DISTRICTS
    if _DISTRICTS is None:
        _DISTRICTS = [(f["properties"], f["geom"]) for f in read_cache(geo_cache("districts", [RAW / "bcgw" / "districts_raw.json"]))]
    return _DISTRICTS


_DGEOM = {}


def district_geom(sd):
    """One district's area (all its BCGW parts, each made valid, unioned)."""
    if sd not in _DGEOM:
        from shapely.ops import unary_union
        _DGEOM[sd] = unary_union([g.buffer(0) for p, g in districts() if int(p["SCHOOL_DISTRICT_NUMBER"]) == sd])
    return _DGEOM[sd]
