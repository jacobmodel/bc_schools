# BC elementary catchments × Fraser rank

A map of BC public elementary catchments, each shaded by its school's Fraser Institute 2026 provincial
percentile, with **personal-use** listing refresh for one selected area at a time.

## Run it

```bash
pip install "shapely>=2" pyproj pdfplumber rapidfuzz pyyaml numpy pillow scipy opencv-python-headless pyarrow
make app                     # rebuild the app (dist/zealty-demo) from data/build: ~2 min (<1 min cached), then its checks
make all                     # the whole pipeline from data/raw (see Pipeline), then the app
make check                   # dist invariants + golden manifest (dist/zealty-demo.sha256)
make public                  # the public website (_site/), checked
make test                    # headless Playwright checks of dist/zealty-demo and _site (LEAFLET_DIR=<leaflet/dist> to run offline)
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

`make all` runs these in order (each step reads what the steps above it wrote to `data/build/`):

| Step | Script | Does |
|---|---|---|
| schools | `fetch_schools.py`, `locate_missing_schools.py` | BCGW WFS → located schools + 59 SD polygons (`data/raw/bcgw/`) |
| fraser | `parse_fraser.py` | Fraser PDF → `fraser.csv` (falls back to `registry/fraser_seed.csv`) |
| match | `match_schools.py` | Fraser ↔ BCGW (city + fuzzy name, `registry/name_overrides.csv`) → `schools.json`, `match_report.md` |
| basemaps | `build_basemap.py <region>` | vector basemap per `registry/regions.yaml` region from `data/raw/basemap/<region>/` (fetched by `fetch_basemap_vectors.py`) |
| streets | `build_streets.py <region>` | offline street-name index for the search box |
| settled | `settled.py <region>` | built-up land (nearest-school areas stop at it) |
| catchments | `build_catchments.py` | districts with a `raw` file in `registry/districts.yaml`: ingest, clip traced vs official, validate → `catchment_report.md` |
| voronoi | `build_voronoi.py` | nearest-school guide cells for `quality: none` districts not built otherwise |
| levels | `build_levels.py` | Metro middle and secondary catchments |
| province | `province.py <sd ...>` | every other district, from `registry/province.yaml` (published GIS, traced maps, nearest-school areas) |
| french | `province.py --french <sd ...>` | French immersion areas |
| app | `build_demo.py` | `dist/zealty-demo/` (districts and search regions: `registry/app.yaml`), then `check_dist.py` |
| public | `build_public.py` | `_site/` without the real estate parts (also run by `.github/workflows/pages.yml`) |

Shared helpers are in `scripts/common.py`: paths, projections (`proj`), polygon cleaning, district polygons, and
GeoParquet caches of the big GeoJSON inputs (`road_features`, `districts`: `data/build/cache/`, not committed, rebuilt
when a source file changes). Other scripts: `geocode.py` (BC Geocoder, SQLite cache), `listings.py` (private listing
refresh), `assemble.py` (older single-page builds), `locator_*.py` (School Locator answers → catchments; lookups are
done by hand), `auto_regions.py`, `fsa_bc.py`, `trace_richmond.py` (used by `build_levels.py`). District-specific
one-offs are in `scripts/districts/`, map tracing and fitting tools in `scripts/tracing/`, and superseded or
one-time scripts in `scripts/oneoff/` (kept for provenance: their outputs in `data/raw/` are still read).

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

All 59 districts with catchments are in the app (`registry/app.yaml`; SD93, francophone, has none), at four levels:
elementary, middle (where a district runs middle schools), secondary and French immersion. Each catchment carries its
own quality label (official, traced, approximate or partial), notes and source; `build_demo.py` prints the counts per
level, and `scripts/check_dist.py` checks that every catchment has a label and every district a source.

## Open questions

- **Direct API access:** may a personal local script call the Zealty MCP directly (not via Claude)? Ask Zealty in writing first.
- **Listings on a shared site** need a written Zealty agreement or a brokerage IDX/DDF feed. Current design: the shared site holds none;
  each visitor refreshes through their own Claude and imports the file locally.
- **A Claude-artifact "refresh" button** using the viewer's own connector is technically close, but confirm with Zealty that it
  counts as "the approved AI assistant".
- **Tracing order** for `quality: none` districts.
