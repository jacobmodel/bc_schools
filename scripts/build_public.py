"""Public website build (GitHub Pages): the built app without the real estate integration.

Copies the built app (dist/zealty-demo) to an output folder and makes it the public site: every listings, rentals
and connector part of the page is removed (the regions marked /*re*/ ... /*/re*/ and <!--re--> ... <!--/re--> in
demo/index.html; a /*pub ... pub*/ comment supplies the no-op stand-ins the rest of the page calls), the Zealty
search hints are dropped from the data (index.json "zregions", each catchment's "search"), and the page is renamed.
The Claude artifact keeps the full page; only this public copy is stripped. Run by .github/workflows/pages.yml on every push to main.

Usage: python3 scripts/build_public.py [src=dist/zealty-demo] [out=_site]"""
import json, re, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
src = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist" / "zealty-demo"
out = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "_site"
NAME = "BC Public School Performance by Catchment"
DESC = ("School catchments across British Columbia, shaded by how each school's students do on the province's "
        "tests. A best-effort map: always confirm with the school district.")

if out.exists():
    shutil.rmtree(out)
shutil.copytree(src, out)
page = out / "index.html"
html = page.read_text(encoding="utf-8")
html = re.sub(r"/\*re\*/.*?/\*/re\*/\n?", "", html, flags=re.S)
html = re.sub(r"<!--re-->.*?<!--/re-->\n?", "", html, flags=re.S)
html = re.sub(r"/\*pub (.*?) pub\*/", r"\1", html, flags=re.S)
swaps = [
    ('<html lang="en">', '<html lang="en" data-public="1">'),
    ("<h3>School catchments × Zealty live</h3>", f"<h3>{NAME}</h3>"),
]
for old, new in swaps:
    if old not in html:
        sys.exit(f"build_public: expected text not found in index.html: {old!r}")
    html = html.replace(old, new, 1)
html, n = re.subn(r"<title>[^<]*</title>", f"<title>{NAME}</title>", html, count=1)   # the artifact's title is set in Claude
if not n:
    sys.exit("build_public: no <title> in index.html")
html = re.sub(r'<meta name="claude:search"[^>]*>', f'<meta name="description" content="{DESC}">', html, count=1)
page.write_text(html, encoding="utf-8")
# data: no Zealty search hints
idx = json.loads((out / "index.json").read_text(encoding="utf-8"))
idx.pop("zregions", None)
(out / "index.json").write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
for f in (out / "d").rglob("*.json"):
    t = json.loads(f.read_text(encoding="utf-8"))
    if isinstance(t, dict) and "features" in t:
        for ft in t["features"]:
            ft.get("properties", {}).pop("search", None)
        f.write_text(json.dumps(t, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
left = re.findall(r"(?i)zealty|zillow|mls|connector|listing", html.replace("zdemo:", ""))
if left:
    sys.exit(f"build_public: listing code left in the public page: {sorted(set(left))}")
(out / ".nojekyll").write_text("")
n = sum(1 for p in out.rglob("*") if p.is_file())
print(f"public site: {n} files in {out}")
