# Raw files not in the repository

Two public source files are larger than GitHub's 100 MB file limit, so they are not committed. The build only
needs the smaller files derived from them, which are committed; download these only to rebuild those.

| File | What it is | Source | Derived file (committed) |
|---|---|---|---|
| `data/raw/fsa/shp/lfsa000b21a_e/` | Forward sortation area (postal) boundaries, 2021 Census | Statistics Canada, boundary files: "Forward sortation areas, digital boundary file" (lfsa000b21a_e.zip) | `data/raw/fsa/fsa_bc.geojson` (scripts/fsa_bc.py) |
| `data/raw/fwa_bays.json` | Freshwater Atlas bays and channels | BC Data Catalogue, WHSE_BASEMAPPING.FWA_BAYS_AND_CHANNELS_POLY (openmaps.gov.bc.ca WFS) | `data/build/bc_sea_bays.json`, `data/build/bc_land.json` |

Also not committed, on purpose: `data/private/` and `dist/private/` (MLS listing data from Zealty.ca: personal,
non-commercial use only, no redistribution).
