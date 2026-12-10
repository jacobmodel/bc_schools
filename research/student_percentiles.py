"""Where do a school's 20th / 50th / 80th-percentile students sit among ALL BC students?
Plus: estimated % exceeding expectations ("Extending") and % meeting-or-exceeding.

For every school x year x grade x skill cell the open FSA data gives the writers' mean, median and SD.
1. Standardise each cell against the provincial distribution for the same year/grade/skill
   (fixes year-to-year drift in the scale):  z = (mean - mu_prov)/sd_prov,  zs = sd/sd_prov.
2. Treat the school's students as a mixture of those normal cells, weighted by number of writers.
   (Checked: FSA scores are near-symmetric - median (mean-median)/SD = -0.016 across 20k school cells.)
3. Read off the mixture's 20th/50th/80th percentiles and convert to provincial student percentiles.
4. % exceeding / meeting-or-exceeding: the published counts are masked in 95% / 84% of school cells, so
   the provincial cut points are inferred from the provincial shares (normal approx) and applied to each
   school's distribution. Validated against the cells where the real count is published.
5. 90% intervals: bootstrap the years (cohort-to-cohort variation) + sampling error in each cell.

Run:  python3 research/student_percentiles.py      -> research/student_percentiles.csv
Fiddle with the parameters below.
"""
import csv
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy.special import ndtr as Phi, ndtri

# ---------------- parameters ----------------
DATA = Path(__file__).parent / "raw" / "fsa_2021_26_csv" / "fsa_2021-22_to_2025-26.csv"
YEARS = ["2021/2022", "2022/2023", "2023/2024", "2024/2025", "2025/2026"]   # pooled window
GRADES = ["04", "07"]
SKILLS = ["Literacy", "Numeracy"]
QUANTILES = (0.20, 0.50, 0.80)        # which students to locate (school-internal percentiles)
MIN_WRITERS_TOTAL = 30                # fewer pooled writer-tests -> flagged "small"
N_BOOT = 400                          # bootstrap draws for the 90% intervals
SEED = 7
# --------------------------------------------


def num(v):
    try:
        x = float(v)
        return x if x > 0 else None
    except (TypeError, ValueError):
        return None


def mixture_quantiles(w, m, s, qs, iters=45):
    """Vectorised mixture quantiles. w, m, s: (B, C) arrays -> {q: (B,) z-values}."""
    W = w.sum(1)
    out = {}
    for q in qs:
        lo, hi = np.full(w.shape[0], -6.0), np.full(w.shape[0], 6.0)
        for _ in range(iters):
            mid = (lo + hi) / 2
            below = (w * Phi((mid[:, None] - m) / s)).sum(1) / W < q
            lo, hi = np.where(below, mid, lo), np.where(below, hi, mid)
        out[q] = (lo + hi) / 2
    return out


def summarise(w, m, s, cut_ext, cut_em):
    """(B, C) arrays -> {metric: (B,) array}."""
    W = w.sum(1)
    out = {f"p{int(q * 100)}": 100 * Phi(z) for q, z in mixture_quantiles(w, m, s, QUANTILES).items()}
    out["mean"] = 100 * Phi((w * m).sum(1) / W)
    out["exceeding"] = 100 * (w * (1 - Phi((cut_ext - m) / s))).sum(1) / W
    out["meeting_or_exceeding"] = 100 * (w * (1 - Phi((cut_em - m) / s))).sum(1) / W
    return out


def main():
    rows = list(csv.DictReader(open(DATA, encoding="cp1252")))
    prov = {}
    for r in rows:
        if (r["DATA_LEVEL"] == "Province Level" and r["SUB_POPULATION"] == "All Students"
                and r["PUBLIC_OR_INDEPENDENT"] == "Province-Total"):
            wr = float(r["NUMBER_WRITERS"])
            sh_ext, sh_em = float(r["NUMBER_EXTENDING"]) / wr, float(r["NUMBER_EMERGING"]) / wr
            prov[(r["SCHOOL_YEAR"], r["GRADE"], r["FSA_SKILL_CODE"])] = (
                float(r["AVG_SCORE"]), float(r["STDEV_SCORE"]), float(ndtri(1 - sh_ext)), float(ndtri(sh_em)))

    schools = defaultdict(lambda: {"cells": [], "expected": 0.0, "wrote": 0.0, "masked_cells": 0})
    meta = {}
    for r in rows:
        if (r["DATA_LEVEL"] != "School Level" or r["SCHOOL_YEAR"] not in YEARS
                or r["GRADE"] not in GRADES or r["FSA_SKILL_CODE"] not in SKILLS):
            continue
        k = r["SCHOOL_NUMBER"]
        meta[k] = (r["SCHOOL_NAME"], r["DISTRICT_NUMBER"], r["DISTRICT_NAME"], r["PUBLIC_OR_INDEPENDENT"])
        s = schools[k]
        e, w = num(r["NUMBER_EXPECTED_WRITERS"]), num(r["NUMBER_WRITERS"])
        if e and w:
            s["expected"] += e
            s["wrote"] += w
        m, sd = num(r["AVG_SCORE"]), num(r["STDEV_SCORE"])
        if not (m and sd and w and w >= 2):
            s["masked_cells"] += 1
            continue
        pm, ps, cx, ce = prov[(r["SCHOOL_YEAR"], r["GRADE"], r["FSA_SKILL_CODE"])]
        ext = num(r["NUMBER_EXTENDING"]) if r["NUMBER_EXTENDING"] not in ("Msk", "") else None
        s["cells"].append({"year": r["SCHOOL_YEAR"], "skill": r["FSA_SKILL_CODE"], "n": w,
                           "z": (m - pm) / ps, "zs": sd / ps, "cut_ext": cx, "cut_em": ce,
                           "actual_ext": None if ext is None else ext / w})

    rng = np.random.default_rng(SEED)
    out = []
    for k, s in schools.items():
        C = s["cells"]
        if not C:
            continue
        name, dnum, dname, sector = meta[k]
        rec = {"mincode": k, "school_name": name, "district": dnum, "district_name": dname, "sector": sector,
               "years": len({c["year"] for c in C}), "writer_tests": int(sum(c["n"] for c in C)),
               "masked_cells": s["masked_cells"],
               "nonpart_rate": round(1 - s["wrote"] / s["expected"], 3) if s["expected"] else None}
        for label, sel in (("all", SKILLS), ("lit", ["Literacy"]), ("num", ["Numeracy"])):
            cs = [c for c in C if c["skill"] in sel]
            if not cs:
                continue
            a = lambda key: np.array([[c[key] for c in cs]], float)
            for key, v in summarise(a("n"), a("z"), a("zs"), a("cut_ext"), a("cut_em")).items():
                rec[f"{label}_{key}"] = round(float(v[0]), 1)
        # bootstrap: resample years -> per-draw cell weights; sampling noise on each cell's mean & SD
        years = sorted({c["year"] for c in C})
        yi = np.array([years.index(c["year"]) for c in C])
        picks = rng.integers(0, len(years), size=(N_BOOT, len(years)))
        counts = np.stack([(picks == j).sum(1) for j in range(len(years))], 1)
        n = np.array([c["n"] for c in C], float)
        w = counts[:, yi] * n
        z, zs = np.array([c["z"] for c in C]), np.array([c["zs"] for c in C])
        mu = z + rng.standard_normal((N_BOOT, len(C))) * zs / np.sqrt(n)
        df = np.maximum(n - 1, 1)
        sd = np.maximum(zs * np.sqrt(rng.chisquare(df, size=(N_BOOT, len(C))) / df), 0.05)
        res = summarise(w, mu, sd, np.array([c["cut_ext"] for c in C]), np.array([c["cut_em"] for c in C]))
        for key, v in res.items():
            lo, hi = np.percentile(v, [5, 95])
            rec[f"all_{key}_lo90"], rec[f"all_{key}_hi90"] = round(float(lo), 1), round(float(hi), 1)
        rec["flags"] = ";".join(f for f, c in (("small", rec["writer_tests"] < MIN_WRITERS_TOTAL),
                                               ("few_years", rec["years"] < 3),
                                               ("high_nonparticipation", (rec["nonpart_rate"] or 0) > 0.25)) if c)
        out.append(rec)

    # validate the % exceeding estimate where the real count is published
    pred, act = [], []
    for s in schools.values():
        for c in s["cells"]:
            if c["actual_ext"] is not None:
                pred.append(100 * (1 - float(Phi((c["cut_ext"] - c["z"]) / c["zs"]))))
                act.append(100 * c["actual_ext"])
    pred, act = np.array(pred), np.array(act)
    if len(pred) > 2:
        print(f"validation, % exceeding on {len(pred)} unmasked school cells: actual mean {act.mean():.1f}% vs "
              f"predicted {pred.mean():.1f}%; MAE {np.abs(pred - act).mean():.1f} pts; r = {np.corrcoef(pred, act)[0, 1]:.2f}")

    ids = {}
    p = Path(__file__).parent / "school_scores.csv"
    if p.exists():
        ids = {r["mincode"]: r["bcgw_id"] for r in csv.DictReader(open(p, encoding="utf-8")) if r.get("bcgw_id")}
    for r in out:
        r["bcgw_id"] = ids.get(r["mincode"], "")

    cols = ["mincode", "bcgw_id", "school_name", "district", "district_name", "sector", "years", "writer_tests",
            "masked_cells", "nonpart_rate"]
    for key in ("p20", "p50", "p80", "mean", "exceeding", "meeting_or_exceeding"):
        cols += [f"all_{key}", f"all_{key}_lo90", f"all_{key}_hi90"]
    for lab in ("lit", "num"):
        cols += [f"{lab}_{k}" for k in ("p20", "p50", "p80", "mean", "exceeding", "meeting_or_exceeding")]
    cols.append("flags")
    out.sort(key=lambda r: -r.get("all_p50", 0))
    dest = Path(__file__).parent / "student_percentiles.csv"
    with open(dest, "w", newline="", encoding="utf-8") as f:
        wtr = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        wtr.writeheader()
        wtr.writerows(out)

    A = [c for s in schools.values() for c in s["cells"]]
    g = lambda key: np.array([[c[key] for c in A]], float)
    res = summarise(g("n"), g("z"), g("zs"), g("cut_ext"), g("cut_em"))
    print("sanity, all BC school writers pooled (expect ~20/50/80, mean ~50, exceeding ~10%, meeting+ ~70%):",
          {k: round(float(v[0]), 1) for k, v in res.items()})
    print(f"wrote {dest} ({len(out)} schools)")


if __name__ == "__main__":
    main()
