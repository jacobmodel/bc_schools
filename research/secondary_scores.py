"""Secondary-school measures from BC Graduation Assessments (Numeracy 10, Literacy 10, Literacy 12), 2021/22-2024/25.
The open file gives writers, counts per proficiency level (often masked) and a SCORE total (rarely masked), but no
spread, so the headline measure is a school percentile, not a student percentile:
  assess_pct   - writer-weighted average of each school's standardised mean score (within year x assessment,
                 across schools), turned into a percentile among BC schools with >= 30 pooled writers
  proficient   - % proficient or extending, pooled over rows where it can be computed (needs unmasked counts)
  extending    - % extending, likewise
Run: python3 research/secondary_scores.py -> research/secondary_scores.csv"""
import csv
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd
from common import match_fsa_to_bcgw

SRC = Path(__file__).parent / "raw" / "grad" / "prof.csv"
YEARS = {"2021/2022", "2022/2023", "2023/2024", "2024/2025"}
MIN_WRITERS = 30


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


rows = [r for r in csv.DictReader(open(SRC, encoding="cp1252"))
        if r["DATA_LEVEL"] == "School Level" and r["SUB_POPULATION"] == "All Students" and r["SCHOOL_YEAR"] in YEARS]
cells = defaultdict(list)  # (year, assessment) -> [(school, writers, mean)]
for r in rows:
    w, sc = num(r["NUMBER_WRITERS"]), num(r["SCORE"])
    if w and sc and w >= 5:
        cells[(r["SCHOOL_YEAR"], r["GRADUATION_ASSESSMENT"])].append((r["SCHOOL_NUMBER"], w, sc / w))
z = defaultdict(lambda: [0.0, 0.0])  # school -> [sum w*z, sum w]
for key, lst in cells.items():
    w = np.array([x[1] for x in lst]); m = np.array([x[2] for x in lst])
    mu = np.average(m, weights=w); sd = np.sqrt(np.average((m - mu) ** 2, weights=w))
    for (sch, wi, mi) in lst:
        z[sch][0] += wi * (mi - mu) / sd; z[sch][1] += wi
prof = defaultdict(lambda: [0.0, 0.0]); ext = defaultdict(lambda: [0.0, 0.0])
meta = {}
for r in rows:
    k = r["SCHOOL_NUMBER"]; meta[k] = (r["SCHOOL_NAME"], r["PUBLIC_OR_INDEPENDENT"])
    w = num(r["NUMBER_WRITERS"]); e, d, p, x = (num(r[c]) for c in ("NUMBER_EMERGING", "NUMBER_DEVELOPING", "NUMBER_PROFICIENT", "NUMBER_EXTENDING"))
    if not w:
        continue
    pe = p + x if p is not None and x is not None else (w - e - d if e is not None and d is not None else None)
    if pe is not None:
        prof[k][0] += pe; prof[k][1] += w
    xx = x if x is not None else (w - e - d - p if None not in (e, d, p) else None)
    if xx is not None:
        ext[k][0] += xx; ext[k][1] += w
out = []
for k, (sz, sw) in z.items():
    if sw < MIN_WRITERS:
        continue
    out.append({"SCHOOL_NUMBER": k, "SCHOOL_NAME": meta[k][0], "PUBLIC_OR_INDEPENDENT": meta[k][1], "writers": int(sw), "z": sz / sw,
                "proficient": round(100 * prof[k][0] / prof[k][1], 1) if prof[k][1] >= MIN_WRITERS else None,
                "extending": round(100 * ext[k][0] / ext[k][1], 1) if ext[k][1] >= MIN_WRITERS else None})
df = pd.DataFrame(out)
df["assess_pct"] = (100 * (df.z.rank(method="average") - 0.5) / len(df)).round(1)
m = match_fsa_to_bcgw(df[["SCHOOL_NUMBER", "SCHOOL_NAME", "PUBLIC_OR_INDEPENDENT"]])
df = df.merge(m[["SCHOOL_NUMBER", "bcgw_id", "bcgw_name"]], on="SCHOOL_NUMBER", how="left")
df.sort_values("assess_pct", ascending=False).to_csv(Path(__file__).parent / "secondary_scores.csv", index=False)
print(len(df), "schools;", df.bcgw_id.notna().sum(), "matched;", df.proficient.notna().sum(), "with % proficient;", df.extending.notna().sum(), "with % extending")
print(df[df.SCHOOL_NAME.str.contains("Sentinel|Rockridge|Handsworth|Point Grey|Lord Byng|Burnaby South|Steveston", regex=True)][["SCHOOL_NAME", "assess_pct", "proficient", "extending", "bcgw_name"]].to_string())
