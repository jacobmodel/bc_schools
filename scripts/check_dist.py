"""Checks on a built app folder (dist/zealty-demo, or the public _site). Plain Python, no shapely, so it also
runs in the GitHub Pages workflow.

  python3 scripts/check_dist.py [dir]                  invariants (exit 1 on any failure)
  python3 scripts/check_dist.py [dir] --public         ... plus the public-site checks (data-public page)
  python3 scripts/check_dist.py --manifest             compare dist/zealty-demo with dist/zealty-demo.sha256;
                                                       for each changed district file, a per-catchment diff
                                                       against the committed (git HEAD) version
  python3 scripts/check_dist.py --write-manifest       rewrite dist/zealty-demo.sha256

Invariants:
  - fewer than 512 files (the artifact host's limit)
  - every catchment has a quality label (official/traced/approximate/partial) and a school; every district a source
  - no listing data in any JSON file (listings come only through the viewer's own connector, at runtime)
  - the MLS disclaimer text in index.html is exactly the pinned one
  - every official/traced school point lies inside its own catchment, except the known cases in
    registry/school_outside_ok.csv (new cases fail)
"""
import csv, hashlib, json, math, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist" / "zealty-demo"
MANIFEST = ROOT / "dist" / "zealty-demo.sha256"
MAX_FILES = 512
QUALITIES = {"official", "traced", "approximate", "partial"}
MLS_SHA256 = "575132173308bcfa3feaa12208d49144978dfee9d50e6b6243efc1f2031ae30a"
LISTING_MARKERS = ["zealty.ca/property", '"listingPrice"', '"mlsNumber"', '"listingId"', '"listPrice"', '"streetAddress"']
LV = {"e": "elementary", "m": "middle", "s": "secondary", "f": "french"}


def files(d):
    return sorted(p for p in d.rglob("*") if p.is_file())


def geometry(g):
    """GeoJSON geometry, or the app's packed form {"t": "P"|"M", "d": delta-integer rings at 1e-5 degrees}."""
    if "coordinates" in g:
        return g["type"], g["coordinates"]

    def ring(r):
        out, x, y = [], 0, 0
        for i in range(0, len(r), 2):
            x += r[i]; y += r[i + 1]
            out.append([x / 1e5, y / 1e5])
        return out
    if g["t"] == "P":
        return "Polygon", [ring(r) for r in g["d"]]
    return "MultiPolygon", [[ring(r) for r in p] for p in g["d"]]


def polygons(g):
    t, c = geometry(g)
    return [c] if t == "Polygon" else c


def in_ring(x, y, r):
    c = False
    j = len(r) - 1
    for i in range(len(r)):
        xi, yi = r[i]; xj, yj = r[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi) + xi:
            c = not c
        j = i
    return c


def inside(g, x, y):
    return any(in_ring(x, y, p[0]) and not any(in_ring(x, y, h) for h in p[1:]) for p in polygons(g))


def area_m2(g):
    tot = 0.0
    for p in polygons(g):
        for k, r in enumerate(p):
            if not r:
                continue
            ky = 110574.0; kx = 111320.0 * math.cos(math.radians(r[0][1]))
            a = sum(r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1] for i in range(len(r) - 1)) / 2
            tot += (abs(a) if k == 0 else -abs(a)) * kx * ky
    return tot


def invariants(d, public=False):
    errs = []
    fs = files(d)
    if len(fs) >= MAX_FILES:
        errs.append(f"{len(fs)} files: must stay under {MAX_FILES} (the artifact host's limit)")
    for p in fs:
        if p.suffix == ".json":
            t = p.read_text(encoding="utf-8")
            for m in LISTING_MARKERS:
                if m in t:
                    errs.append(f"listing-like data ({m}) in {p.relative_to(d)}")
    html = (d / "index.html").read_text(encoding="utf-8")
    if public:  # the public site carries no listing code at all (scripts/build_public.py strips it)
        if "data-public" not in html.split(">", 2)[1]:
            errs.append("public build: <html> lacks data-public")
        left = sorted(set(re.findall(r"(?i)zealty|zillow|mls|connector|listing", html)))
        if left:
            errs.append(f"public build: listing code left in index.html: {left}")
        if "zregions" in (d / "index.json").read_text(encoding="utf-8"):
            errs.append("public build: Zealty search regions left in index.json")
    else:  # the artifact shows listings, so it must carry the MLS® disclaimer exactly
        m = re.search(r'const MLS_FALLBACK = ("(?:[^"\\]|\\.)*");', html)
        if not m or hashlib.sha256(json.loads(m.group(1)).encode()).hexdigest() != MLS_SHA256:
            errs.append("MLS disclaimer (MLS_FALLBACK in index.html) missing or changed")
    idx = json.load(open(d / "index.json", encoding="utf-8"))
    srcs = idx["sources"]["districts"]
    for sd in idx["districts"]:
        if not srcs.get(sd):
            errs.append(f"SD{sd}: no source attribution")
    ok = {(r["level"], int(r["sd"]), r["school"]) for r in csv.DictReader(open(ROOT / "registry" / "school_outside_ok.csv", encoding="utf-8"))}
    n = outside = 0
    for p in sorted((d / "d").glob("*/*.json")):
        lv = p.parent.name
        for f in json.load(open(p, encoding="utf-8"))["features"]:
            q = f["properties"]
            n += 1
            if q.get("quality") not in QUALITIES:
                errs.append(f"{p.relative_to(d)} {q.get('school')}: quality {q.get('quality')!r}")
            if not q.get("school"):
                errs.append(f"{p.relative_to(d)} key {q.get('key')}: no school")
            if q.get("quality") in ("official", "traced") and q.get("lat") is not None and not inside(f["geometry"], q["lon"], q["lat"]):
                outside += 1
                if (LV[lv], q["sd"], q["school"]) not in ok:
                    errs.append(f"{p.relative_to(d)} {q['school']} ({q['quality']}): school is outside its own catchment")
    print(f"check_dist: {d}: {len(fs)} files, {n} catchments, {outside} known schools outside their own area, "
          f"{len(errs)} problems")
    for e in errs:
        print("  FAIL", e)
    return not errs


def digest(d):
    return {str(p.relative_to(d)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files(d)}


def write_manifest():
    MANIFEST.write_text("".join(f"{h}  {k}\n" for k, h in sorted(digest(DIST).items())))
    print("wrote", MANIFEST)


def catchment_diff(rel):
    """Per-catchment comparison of a district file against its committed version."""
    try:
        old = json.loads(subprocess.run(["git", "show", f"HEAD:dist/zealty-demo/{rel}"], cwd=ROOT, capture_output=True,
                                        check=True).stdout)
    except subprocess.CalledProcessError:
        print(f"    (no committed version of {rel})"); return
    new = json.load(open(DIST / rel, encoding="utf-8"))
    key = lambda f: (f["properties"]["school"], f["properties"].get("key"))
    a = {key(f): f for f in old["features"]}; b = {key(f): f for f in new["features"]}
    for k in sorted(set(a) - set(b)):
        print(f"    removed: {k[0]}")
    for k in sorted(set(b) - set(a)):
        print(f"    added:   {k[0]}")
    for k in sorted(set(a) & set(b)):
        pa, pb = a[k]["properties"], b[k]["properties"]
        props = [x for x in set(pa) | set(pb) if pa.get(x) != pb.get(x)]
        A, B = area_m2(a[k]["geometry"]), area_m2(b[k]["geometry"])
        same_geom = geometry(a[k]["geometry"]) == geometry(b[k]["geometry"])
        if props or not same_geom:
            print(f"    {k[0]}: area {A / 1e6:.3f} -> {B / 1e6:.3f} km2 ({(B - A) / A * 100 if A else 0:+.2f}%)"
                  f"{'' if same_geom else ', geometry changed'}{', properties: ' + ', '.join(sorted(props)) if props else ''}")


def check_manifest():
    want = dict(reversed(l.split("  ", 1)) for l in MANIFEST.read_text().splitlines())
    have = digest(DIST)
    changed = sorted(k for k in set(want) & set(have) if want[k] != have[k])
    added, removed = sorted(set(have) - set(want)), sorted(set(want) - set(have))
    print(f"manifest: {len(have)} files; {len(changed)} changed, {len(added)} added, {len(removed)} removed")
    for k in added:
        print("  added  ", k)
    for k in removed:
        print("  removed", k)
    for k in changed:
        print("  changed", k)
        if k.startswith("d/"):
            catchment_diff(k)
    return not (changed or added or removed)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if "--write-manifest" in sys.argv:
        write_manifest()
    elif "--manifest" in sys.argv:
        sys.exit(0 if check_manifest() else 1)
    else:
        sys.exit(0 if invariants(Path(args[0]) if args else DIST, public="--public" in sys.argv) else 1)
