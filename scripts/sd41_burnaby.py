"""SD41 Burnaby: name the catchment areas placed by vector_pdf_catchment.py from the district's per-school maps
(data/raw/41/maps, sent by the district in December 2026) and write data/raw/41/traced_{elementary,secondary,french}.geojson.

Inputs (made with scripts/vector_pdf_catchment.py, metro roads):
  work_all_boundaries.geojson  every map, thickest stroke
  work_red.geojson             RED=1 MIN_WIDTH=2.5: the early French immersion maps and University Highlands (red line, dark frame)
  work_latefi.geojson          RED=1 ALL=1: the 2022 late French immersion map (two areas)
Each regular area must contain its own school; each immersion area must cover most of its school's regular area
(the red immersion line often runs along the school's own street, leaving the school point just outside it)."""
import json, sys
from pathlib import Path
from shapely.geometry import shape, mapping, Point, MultiPoint
from shapely.ops import transform, voronoi_diagram
from pyproj import Transformer
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import province

D = ROOT / "data/raw/41"
T = Transformer.from_crs(4326, 26910, always_xy=True).transform
B = Transformer.from_crs(26910, 4326, always_xy=True).transform
load = lambda n: {f["properties"]["file"]: transform(T, shape(f["geometry"])) for f in json.load(open(D / n))["features"]}
allb, red = load("work_all_boundaries.geojson"), load("work_red.geojson")
late = list(load("work_latefi.geojson")["ELEMENTARY_LATEFI_2022.pdf"].geoms)
pts = lambda lvl: {s["name"]: transform(T, Point(s["lon"], s["lat"])) for s in province.schools(41, lvl)}

REG = "From the district's catchment map for this school (marked revised April 2006; posted 2018), placed by matching its street names to BC's Digital Road Atlas. Confirm an address with the district."
NEW = "From the district's catchment map for this school (September 2010), placed by matching its street names to BC's Digital Road Atlas. Confirm an address with the district."


def write(name, feats):
    json.dump({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"School": s, "Note": n}, "geometry": mapping(transform(B, g))} for s, g, n in feats]},
        open(D / name, "w"))
    print(f"{name}: {len(feats)} areas")


def regular(lvl, files):
    S, out = pts(lvl), []
    for f in files:
        g = red[f] if f in red and allb[f].area < 1e4 else allb[f]
        inside = [n for n, p in S.items() if g.contains(p)]
        assert len(inside) == 1, (f, inside)
        out.append((inside[0], g, NEW if f in ("University-Highlands-2018.pdf", "Westridge-2018.pdf") else REG))
    missing = set(S) - {n for n, _, _ in out}
    assert not missing, missing
    return out


elem_files = sorted(k for k in allb if k.endswith("-2018.pdf") or k == "forest_grove_2006.pdf")
sec_files = ["Alpha_Secondary_2021.pdf", "b_creek.pdf", "bby_central.pdf", "bby_mountain.pdf", "bby_north.pdf", "bby_south.pdf", "cariboo_hill.pdf", "moscrop.pdf"]
elem = regular("elementary", elem_files)
write("traced_elementary.geojson", elem)
write("traced_secondary.geojson", regular("secondary", sec_files))

# French immersion: early (Kindergarten entry, 2010 maps) and late (Grade 6 entry, 2022 map)
own = {s: g for s, g, _ in elem}
EFI = "Early French immersion area (Kindergarten entry) from the district's map (September 2010), placed by matching street names to BC's Digital Road Atlas."
efi = {"AubreyEFI.pdf": ["Aubrey Elementary"], "BrantfordEFI.pdf": ["Brantford Elementary"],
       "Inman+CascadeEFI.pdf": ["École Inman Elementary", "Cascade Heights Elementary"], "MarlboroEFI.pdf": ["École Marlborough Elementary"],
       "SeaforthEFI.pdf": ["Ecole Seaforth Elementary"], "SperlingEFI.pdf": ["Sperling Elementary"], "WestridgeEFI.pdf": ["Westridge Elementary"]}
fr = []
for f, names in efi.items():
    g = red[f]
    for n in names:
        cover = g.intersection(own[n]).area / own[n].area
        assert cover > 0.9, (f, n, cover)
    if len(names) == 1:
        fr.append((names[0], g, EFI))
    else:   # one shared area for two schools: split it by nearest school
        S = pts("elementary")
        cells = voronoi_diagram(MultiPoint([S[n] for n in names]), envelope=g.envelope.buffer(5000))
        for n in names:
            cell = next(c for c in cells.geoms if c.contains(S[n]))
            other = [m for m in names if m != n][0]
            fr.append((n, g.intersection(cell), EFI + f" The district's map gives one area shared with {other}; the split shown is by nearest school."))
# late immersion: the west area is Marlborough's (it already has an early area), the east area Armstrong's
east = max(late, key=lambda q: q.intersection(own["Armstrong Elementary"]).area)
west = max(late, key=lambda q: q.intersection(own["École Marlborough Elementary"]).area)
assert east is not west and east.intersection(own["Armstrong Elementary"]).area / own["Armstrong Elementary"].area > 0.9
fr.append(("Armstrong Elementary", east, "Late French immersion area (Grade 6 entry) from the district's map (September 2022), placed by matching street names to BC's Digital Road Atlas."))
fr = [(n, g, note + (" École Marlborough also offers late French immersion (Grade 6 entry) for the western half of Burnaby (district's 2022 map)."
                     if n == "École Marlborough Elementary" else "")) for n, g, note in fr]
write("traced_french.geojson", fr)
