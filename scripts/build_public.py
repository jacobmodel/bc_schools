"""Public website build (GitHub Pages): the built app without the real estate integration.

Copies the built app (dist/zealty-demo) to an output folder and switches its page to public mode: the
<html data-public> flag hides every listings, rentals and connector part (they only work inside Claude and never
carry listing data here), and the page is renamed. Run by .github/workflows/pages.yml on every push to main.

Usage: python3 scripts/build_public.py [src=dist/zealty-demo] [out=_site]"""
import shutil, sys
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
import re
swaps = [
    ('<html lang="en">', '<html lang="en" data-public="1">'),
    ("<title>Catchments × Zealty live</title>", f"<title>{NAME}</title>"),
    ("<h3>School catchments × Zealty live</h3>", f"<h3>{NAME}</h3>"),
]
for old, new in swaps:
    if old not in html:
        sys.exit(f"build_public: expected text not found in index.html: {old!r}")
    html = html.replace(old, new, 1)
html = re.sub(r'<meta name="claude:search"[^>]*>', f'<meta name="description" content="{DESC}">', html, count=1)
page.write_text(html, encoding="utf-8")
(out / ".nojekyll").write_text("")
n = sum(1 for p in out.rglob("*") if p.is_file())
print(f"public site: {n} files in {out}")
