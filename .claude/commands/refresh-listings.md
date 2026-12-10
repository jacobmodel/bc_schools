---
description: Refresh home listings for one selected area (personal use, via your Zealty connector)
argument-hint: area=sd44:HIGHLAND,CARISBROOKE [type=HSE|TWN|APT[,…]] [beds>=N] [price<=N] [newer-than=7d]
---

You are refreshing listings **for the user who ran this command, for their personal, non-commercial use**,
through their own Zealty.ca connector (a licensed BC brokerage feed). Zealty's terms allow an approved AI
assistant to search on the user's behalf; they prohibit redistribution, systematic extraction, building
databases, and unapproved bots or scripts. So:

- One area per run. **Hard cap: 200 listings.** Never loop over all of BC or over many areas.
- Never write listings into `site/`, the public build, git, or anything deployed or shared
  (including shareable Claude artifacts). Output only to `data/private/` and `dist/private/` (gitignored).
- Don't call the Zealty endpoint from a script: only you, via the connector tools, call it.

Arguments: `$ARGUMENTS`

## Steps

1. **Parse arguments.** `area=` is required (grammar: `sdNN`, `sdNN:KEY1,KEY2`, several joined with `;`).
   Optional: `type=` (HSE, TWN, APT, comma-separated), `beds>=`, `price<=`, `newer-than=` (e.g. `7d`).
   If `area` is missing, ask for it.

2. **Resolve the area:** run `python3 scripts/listings.py resolve "<area>"`. It prints the slug, bbox
   (`[west, south, east, north]`), centroid, catchment keys and `zealty_regions`. If it errors on unknown keys,
   show the error and stop.

3. **Narrow large regions.** For each `zealty_regions` code, call the Zealty `get_neighborhoods` tool.
   If the area is a few catchments (not a whole district) and the region is large, choose only the
   neighbourhoods whose names or centres fall inside the bbox (if the tool gives no coordinates, use your
   local knowledge conservatively and prefer including a borderline neighbourhood over missing it: the
   clipping step removes anything outside the area). Pass them as `areaNames`.

4. **Search.** Call `search_listings` with the region(s), the user's filters (map `type`, `beds>=`→minimum
   bedrooms, `price<=`→maximum price, `newer-than`→recency, using whatever parameter names the tool's schema
   defines), status active, `limit: 50`. Page only until the area is covered or **200 total** are collected.
   If you hit 200, stop and tell the user to narrow the filters.

5. **Transcribe** every result into `data/private/listings/_raw/<slug>.json` as a JSON array of
   `{mls, address, price, beds, baths, sqft, type, url, listed}` (numbers as numbers; `mls` from the URL slug if
   not given; `address` including the city, e.g. "1234 Example Rd, North Vancouver"). Copy values exactly; do not
   invent missing fields (use null).

6. **Geocode, clip, diff, write:** run
   `python3 scripts/listings.py ingest "<area>" data/private/listings/_raw/<slug>.json --query '<json of the filters + regions + areaNames you used>'`.
   It de-duplicates by MLS number, geocodes with the BC Geocoder (cached in `data/private/geocode_cache.sqlite`,
   ~1 req/s, score ≥ 90, boat-access/island addresses dropped as "not located"), keeps only listings inside the
   selected catchments, attaches catchment / percentile / edge distance, writes
   `data/private/listings/<slug>.json` (with `retrieved_at`, the query, the source and the MLS® note verbatim)
   and prints the diff vs the last refresh of this area.

7. **Rebuild the private page only:** `python3 scripts/assemble.py --private` → `dist/private/index.html`.

8. **Report to the user:** how many fetched / duplicates / kept in area / outside / not located (list them),
   edge warnings, and the diff (new, removed, price changes). Present the kept listings as a short table
   (address with link, price, beds, catchment, percentile, edge warning). End with the MLS® disclosure note
   from the tool results, verbatim, as the final line.

9. **Safety check:** run `grep -rl "zealty.ca/property" site/ || echo clean` and confirm it prints `clean`.

Optional: if — and only if — the user asks, offer a scheduled task that re-runs this exact command for
this one saved area (e.g. weekly).
