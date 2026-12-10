PY ?= python3
FRASER_PDF ?= data/raw/fraser/bc-elem-2026.pdf

all: schools fraser match catchments voronoi public
schools:    ; cd scripts && $(PY) fetch_schools.py && $(PY) locate_missing_schools.py
fraser:     ; cd scripts && $(PY) parse_fraser.py $(if $(wildcard $(FRASER_PDF)),../$(FRASER_PDF),)
match:      ; cd scripts && $(PY) match_schools.py
catchments: ; cd scripts && $(PY) build_catchments.py
voronoi:    ; cd scripts && $(PY) build_voronoi.py
public:     ; cd scripts && $(PY) assemble.py
private:    ; cd scripts && $(PY) assemble.py --private
test:       ; node tests/ui.test.js
.PHONY: all schools fraser match catchments voronoi public private test
