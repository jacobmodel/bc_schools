#!/bin/bash
# Basemap, street index and built-up land for regions listed in registry/regions.yaml. Usage: build_region.sh id [id...]
cd "$(dirname "$0")"
for id in "$@"; do
  read w s e n < <(python3 -c "
import yaml; r=next(r for r in yaml.safe_load(open('../registry/regions.yaml')) if r['id']=='$id'); print(*r['bbox'])")
  python3 fetch_basemap_vectors.py $s $w $n $e $id 2>&1 | grep -v "^  \|Traceback" | tr '\n' ' '
  python3 build_basemap.py $id $s $w $n $e 0.1 2>&1 | tail -1 | sed 's#.*/##'
  python3 build_streets.py $id >/dev/null && python3 settled.py $id
done
