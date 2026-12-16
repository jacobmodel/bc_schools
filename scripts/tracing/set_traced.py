"""Point a district's registry entries at its traced Baragar catchments.
Usage: python3 scripts/tracing/set_traced.py SD "District name" level [level ...]"""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import ROOT
import re, sys
from pathlib import Path
sd, name, levels = int(sys.argv[1]), sys.argv[2], sys.argv[3:]
src = (f"Traced from {name} School District's catchment maps (Baragar District Intelligence viewer, 2026), "
       "placed by the viewer's street grid")
p = ROOT / "registry" / "province.yaml"; s = p.read_text()
if f"- sd: {sd}\n" not in s:  # districts on the default (nearest-school) setup have no entry yet
    s = s.rstrip("\n") + f"\n- sd: {sd}\n  name: {name}\n"
i = s.index(f"- sd: {sd}\n"); j = s.find("\n- sd:", i + 5); j = len(s) if j < 0 else j
body = s[i:j].splitlines()
keep = [l for l in body if not re.match(r"  (source|clip_land|elementary|middle|secondary):", l)]
keep += ["  clip_land: true", f"  source: {src}"]
keep += [f"  {l}: {{kind: polygons, path: data/raw/{sd}/traced_{l}.geojson, name_field: School, quality: traced}}" for l in levels]
p.write_text(s[:i] + "\n".join(keep) + s[j:])
d = ROOT / "registry" / "districts.yaml"; t = d.read_text()
i = t.index(f"- sd: {sd}\n"); j = t.find("\n- sd:", i + 5); j = len(t) if j < 0 else j
body = [l for l in t[i:j].splitlines() if not l.startswith("  attribution:")]
body.insert(1, f"  attribution: {name} School District catchment maps (via Baragar District Intelligence), traced from screenshots")
d.write_text(t[:i] + "\n".join(body) + t[j:])
print("\n".join(keep))
