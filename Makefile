# The whole pipeline, in order. Each step reads what the steps above it wrote (data/build/) and registry/*.
#   make app      rebuild the app (dist/zealty-demo) from data/build as it is (about 2 minutes; under 1 minute when
#                 the street labels of unchanged catchments are cached in data/build/cache/edges.json)
#   make all      everything from the downloaded sources (data/raw), then the app and its checks
PY ?= python3
FRASER_PDF ?= data/raw/fraser/bc-elem-2026.pdf
# districts province.py builds (the rest of registry/app.yaml's districts come from build_catchments.py, i.e. a
# registry/districts.yaml entry with a "raw" file, or from build_voronoi.py)
PROVINCE_SDS = 5 6 8 10 19 20 22 23 27 28 33 34 35 41 42 46 47 48 49 50 51 52 53 54 57 58 59 60 61 62 63 64 67 68 \
               69 70 71 72 73 74 75 78 79 81 82 83 84 85 87 91 92
REGIONS = $(shell $(PY) -c "import yaml; print(' '.join(r['id'] for r in yaml.safe_load(open('registry/regions.yaml'))))")

all: schools fraser match basemaps streets settled catchments voronoi levels province french snap app check
schools:    ; cd scripts && $(PY) fetch_schools.py && $(PY) locate_missing_schools.py
fraser:     ; cd scripts && $(PY) parse_fraser.py $(if $(wildcard $(FRASER_PDF)),../$(FRASER_PDF),)
match:      ; cd scripts && $(PY) match_schools.py
basemaps:   ; cd scripts && for r in $(REGIONS); do $(PY) build_basemap.py $$r || exit 1; done
streets:    ; cd scripts && for r in $(REGIONS); do $(PY) build_streets.py $$r || exit 1; done
settled:    ; cd scripts && for r in $(REGIONS); do $(PY) settled.py $$r || exit 1; done
catchments: ; cd scripts && $(PY) build_catchments.py
voronoi:    ; cd scripts && $(PY) build_voronoi.py
levels:     ; cd scripts && $(PY) build_levels.py
province:   ; cd scripts && $(PY) province.py $(PROVINCE_SDS)
french:     ; cd scripts && $(PY) province.py --french $$($(PY) -c "import yaml; print(*yaml.safe_load(open('../registry/app.yaml'))['districts'])")
snap:       ; cd scripts && $(PY) snap_approx.py   # approximate areas follow streets / elementary lines
app:        ; cd scripts && $(PY) build_demo.py
check:      ; $(PY) scripts/check_dist.py && $(PY) scripts/check_dist.py --manifest
public:     ; $(PY) scripts/build_public.py dist/zealty-demo _site && $(PY) scripts/check_dist.py _site --public
private:    ; cd scripts && $(PY) assemble.py --private
test:       ; node tests/ui.test.js
.PHONY: all schools fraser match basemaps streets settled catchments voronoi levels province french snap app check public private test
