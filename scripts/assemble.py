"""Assemble the builds.

  python assemble.py            → site/data/*  (public: no listings, ever)
  python assemble.py --private  → dist/private/index.html  (single file, data + listings inlined)
        [--basemap]             also bake an NRCan CBMT image for each listings area (offline use)
        [--no-listings]         single-file build without listings (e.g. for a shareable artifact)
"""
import argparse, base64, glob, io, json, math, re, sys
from datetime import date
from pathlib import Path
from common import ROOT, BUILD, PRIVATE, load_yaml, dump_json, http_get

SITE = ROOT / "site"
DIST = ROOT / "dist" / "private"
SCHOOL_KEYS = ("id", "name", "locality", "sd", "category", "level", "facility", "efi", "francophone", "lat", "lon", "catchment", "url")


def public_data():
    reg = load_yaml(ROOT / "registry" / "districts.yaml")
    schools = json.loads((BUILD / "schools.json").read_text())
    slim = []
    for s in schools:
        if s["facility"] in ("Continuing Education School", "Distance Learning", "Online Learning") or not s["lat"]:
            continue
        r = {k: s.get(k) for k in SCHOOL_KEYS if s.get(k) not in (None, False, "")}
        f = s.get("fraser")
        if f:
            r["f"] = [f["rank"], f["rank5"], f["rating"], f["rating5"], f["trend"]]
        slim.append(r)
    districts = json.loads((BUILD / "districts.geojson").read_text())
    from shapely.geometry import shape, mapping
    for f in districts["features"]:  # trim for the picker (~400 m tolerance; outlines only)
        g = shape(f["geometry"]).simplify(0.004, preserve_topology=True)
        f["geometry"] = json.loads(json.dumps(mapping(g)), parse_float=lambda v: round(float(v), 3))
    files = {"schools.json": slim, "districts.geojson": districts}
    regpub = []
    for e in reg:
        regpub.append({k: e.get(k) for k in ("sd", "name", "quality", "licence", "attribution", "locator",
                                              "zealty_regions", "rms_m") if e.get(k) is not None})
    files["registry.json"] = regpub
    for p in sorted((BUILD / "catchments").glob("*.geojson")):
        files[f"catchments/{p.name}"] = json.loads(p.read_text())
    files["meta.json"] = {"built": date.today().isoformat(), "n_fraser": 1032,
                          "fraser": "Fraser Institute, Report Card on British Columbia's Elementary Schools 2026 (2024/25 FSA)",
                          "fraser_rows": sum(1 for _ in open(BUILD / "fraser.csv")) - 1}
    return files


def write_public(files):
    out = SITE / "data"
    for p in out.rglob("*"):
        if p.is_file():
            p.unlink()
    for name, obj in files.items():
        dump_json(obj, out / name)
    total = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"public data → {out} ({len(files)} files, {total/1024:,.0f} KB)", file=sys.stderr)


def bake_basemap(bbox, max_px=4000):
    """NRCan CBMT export at ~zoom-14 resolution for a lon/lat bbox → (webp data URL, [[s,w],[n,e]])."""
    from PIL import Image
    R = 6378137.0
    fx = lambda lon: math.radians(lon) * R
    fy = lambda lat: math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * R
    w, s, e, n = bbox
    pad = 0.01
    w, s, e, n = w - pad, s - pad, e + pad, n + pad
    x0, y0, x1, y1 = fx(w), fy(s), fx(e), fy(n)
    res = 9.554628535647032  # m/px at zoom 14
    W, H = int((x1 - x0) / res), int((y1 - y0) / res)
    if max(W, H) > max_px:
        k = max(W, H) / max_px
        W, H, res = int(W / k), int(H / k), res * k
    canvas = Image.new("RGB", (W, H), "white")
    TW, TH = 1000, 960
    for ty in range(0, H, TH):
        for tx in range(0, W, TW):
            tw, th = min(TW, W - tx), min(TH, H - ty)
            bx0, bx1 = x0 + tx * res, x0 + (tx + tw) * res
            by1, by0 = y1 - ty * res, y1 - (ty + th) * res
            url = ("https://maps-cartes.services.geo.ca/server2_serveur2/rest/services/BaseMaps/CBMT_CBCT_GEOM_3857/"
                   f"MapServer/export?bbox={bx0},{by0},{bx1},{by1}&bboxSR=3857&imageSR=3857&size={tw},{th}&format=png&f=image")
            canvas.paste(Image.open(io.BytesIO(http_get(url))).convert("RGB"), (tx, ty))
    buf = io.BytesIO()
    canvas.save(buf, "WEBP", quality=70)
    inv = lambda y: math.degrees(2 * math.atan(math.exp(y / R)) - math.pi / 2)
    bounds = [[inv(y1 - H * res), w], [n, math.degrees((x0 + W * res) / R)]]
    print(f"  basemap {W}x{H}px {len(buf.getvalue())/1024:,.0f} KB", file=sys.stderr)
    return "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode(), bounds


def write_private(files, listings=True, basemap=False, out_dir=DIST, bake_sds=()):
    L = []
    if listings:
        for p in sorted((PRIVATE / "listings").glob("*.json")):
            L.append(json.loads(p.read_text()))
    maps = []
    if basemap:
        for doc in L:
            url, bounds = bake_basemap(doc["bbox"])
            maps.append({"slug": doc["slug"], "url": url, "bounds": bounds})
    if bake_sds:
        from shapely.geometry import shape
        from shapely.ops import unary_union
        u = unary_union([shape(f["geometry"]) for sd in bake_sds for f in files[f"catchments/{sd}.geojson"]["features"]])
        url, bounds = bake_basemap(u.bounds)
        maps.append({"slug": "+".join(f"sd{s}" for s in bake_sds), "url": url, "bounds": bounds})
    html = (SITE / "index.html").read_text(encoding="utf-8")
    css = (SITE / "style.css").read_text(encoding="utf-8")
    lcss = (SITE / "vendor" / "leaflet.css").read_text(encoding="utf-8")
    ljs = (SITE / "vendor" / "leaflet.js").read_text(encoding="utf-8")
    app = (SITE / "app.js").read_text(encoding="utf-8")
    safe = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    boot = (f"window.__BUILD__={safe({'private': listings, 'data': files, 'listings': L, 'basemaps': maps})};")
    html = html.replace('<link rel="stylesheet" href="vendor/leaflet.css">', f"<style>{lcss}</style>")
    html = html.replace('<link rel="stylesheet" href="style.css">', f"<style>{css}</style>")
    html = html.replace('<script src="vendor/leaflet.js"></script>', f"<script>{ljs}</script>")
    html = html.replace('<script src="app.js"></script>', f"<script>{boot}</script>\n<script>{app}</script>")
    assert "src=\"app.js\"" not in html and "href=\"style.css\"" not in html
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "index.html"
    out.write_text(html, encoding="utf-8")
    print(f"private build → {out} ({out.stat().st_size/1024:,.0f} KB, {sum(len(d['listings']) for d in L)} listings in {len(L)} areas)", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--private", action="store_true")
    ap.add_argument("--basemap", action="store_true")
    ap.add_argument("--no-listings", action="store_true")
    ap.add_argument("--artifact", action="store_true", help="single-file PUBLIC build (no listings) → dist/artifact/")
    ap.add_argument("--bake", default="", help="districts to bake a basemap for, e.g. 44,45")
    a = ap.parse_args()
    files = public_data()
    bake = tuple(int(s) for s in a.bake.split(",") if s)
    if a.artifact:
        write_private(files, listings=False, out_dir=ROOT / "dist" / "artifact", bake_sds=bake)
    elif a.private:
        write_private(files, listings=not a.no_listings, basemap=a.basemap, bake_sds=bake)
    else:
        write_public(files)


if __name__ == "__main__":
    main()
