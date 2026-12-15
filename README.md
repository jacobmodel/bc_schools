# BC elementary catchments × Fraser rank

A map of BC public elementary catchments, each shaded by its school's Fraser Institute 2026 provincial
percentile, with **personal-use** listing refresh for one selected area at a time.

## Run it

```bash
pip install "shapely>=2" pyproj pdfplumber rapidfuzz pyyaml numpy pillow
make all                     # fetch BCGW schools + districts, parse Fraser PDF, match, build catchments, public data
python3 -m http.server -d site 8000     # public site → http://localhost:8000
make test                    # headless Playwright checks at 1400/400/360 px, light + dark
```

Builds:

| Build | Command | Contains listings? | Where |
|---|---|---|---|
| App (Claude artifact) | `python3 scripts/build_demo.py` | live, through each viewer's own connector; never stored | `dist/zealty-demo/` |
| Public website (GitHub Pages) | `python3 scripts/build_public.py` (run by `.github/workflows/pages.yml`) | **never** (real estate parts hidden) | `_site/` (not committed) |
| Public, older single-page build | `python3 scripts/assemble.py` | **never** | `site/` (not committed) |
| Private (single file) | `python3 scripts/assemble.py --private [--basemap]` | yes, from `data/private/listings/` | `dist/private/index.html` (gitignored) |
| Artifact / offline public | `python3 scripts/assemble.py --artifact --bake 44,45` | never | `dist/artifact/index.html` (gitignored) |

Listings: in Claude Code, from this folder, run e.g.
`/refresh-listings area=sd44:HIGHLAND,CARISBROOKE type=HSE beds>=3 price<=2600000`
(see `.claude/commands/refresh-listings.md`). On the public/shared site the "Refresh listings" button copies
this command for the visitor's **own** Claude; the visitor imports the resulting JSON (or any CSV) into the page,
where it is processed in their browser only.

## Pipeline

| Script | Does |
|---|---|
| `scripts/fetch_schools.py` | BCGW WFS → 1,872 located schools (`SOURCE_DATA_ID` is the id; `SCHOOL_NUMBER` is a constant) + 59 SD polygons (`WHSE_TANTALIS.TA_SCHOOL_DISTRICTS_SVW`) |
| `scripts/parse_fraser.py` | Fraser PDF → `fraser.csv`. Two table columns per page, crop each half; trend glyphs are a symbol font (`p`=▲, `q`=▼). Falls back to `registry/fraser_seed.csv` with no PDF. |
| `scripts/match_schools.py` | Fraser ↔ BCGW by city (+ `registry/city_aliases.csv`) then `token_set_ratio ≥ 90`; overrides in `registry/name_overrides.csv`; report in `data/build/match_report.md` |
| `scripts/build_catchments.py` | per-district ingest, clip traced vs official, validation, ~1 m simplify; report in `data/build/catchment_report.md` |
| `scripts/build_voronoi.py` | nearest-school guide cells for `quality: none` districts |
| `scripts/geocode.py` | BC Geocoder, SQLite cache, ~1 req/s, score ≥ 90, unit/lot stripping |
| `scripts/listings.py` | `resolve` an area; `ingest` Zealty results → de-dup, cap 200, locate, clip, diff, private JSON |
| `scripts/assemble.py` | public / private / artifact builds |

## Verification (2026-12-08)

- Fraser parse: **1,032 / 1,032 rows**; spot checks 5/5 (Westcot 1 · 10.0, Highlands 91 · 8.4, Norgate 918 · 3.8,
  Hollyburn 212 · 7.2, Cleveland 369 · 6.5).
- Match: **1,024 / 1,032 (99.2%; 99.5% excluding 3 closed schools)**, no many-to-one. Unmatched: Crescent Heights
  Academy, G.A.D., Regent Road (Surrey), Stitó:s Lá:lém Totí:lt (Chilliwack), Daaxiigan Sk’ada´a Ne´e (Masset) —
  not in the BCGW layer — plus Parkway, Giant's Head, Carmi (closed). Two overrides are marked *PROBABLE* (Spruceland,
  c’ǝsqǝnelǝ/c'usqunela) — please eyeball.
- SD44 (official, 26): every school inside its own polygon 25/25 (Cloverley has no BCGW point yet); max overlap 306 m²
  (< 600); no gaps. Median catchment **77th** ✔.
- SD45 (traced, 10): 10/10 inside; clipped 148 m² (Westcot) + 113 m² (Hollyburn) against SD44 official; no overlaps.
  Median **94th** ✔.
- Persona pin 49.3349,-123.1500 → Ridgeview, "~60 m from Hollyburn (approximate boundary)" ✔.
- Playwright: 1400/400/360 px × light/dark — no page errors, no horizontal scroll, legend visible ✔.
- Refresh test `sd44:HIGHLAND,CARISBROOKE` (HSE, 3+ bd, ≤ $2.6M): 71 fetched, 1 duplicate (same address listed under
  two MLS numbers), 14 inside the catchments — all verified point-in-polygon; feed coordinates agree with the
  BC Geocoder within 0–8 m; cap not hit; MLS® note present ✔. `grep -r "zealty.ca/property" site/` → clean ✔.

## Districts

Only SD44 (official) and SD45 (traced) have polygons. SD39 Vancouver is recorded as a candidate (VSB publishes
shapefiles) but `www.vsb.bc.ca` isn't on this environment's network allowlist yet. All other districts show school
points + optional nearest-school guide.

## Open questions

- **Direct API access:** may a personal local script call the Zealty MCP directly (not via Claude)? Ask Zealty in writing first.
- **Listings on a shared site** need a written Zealty agreement or a brokerage IDX/DDF feed. Current design: the shared site holds none;
  each visitor refreshes through their own Claude and imports the file locally.
- **A Claude-artifact "refresh" button** using the viewer's own connector is technically close, but confirm with Zealty that it
  counts as "the approved AI assistant".
- **Tracing order** for `quality: none` districts.
