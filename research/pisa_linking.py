"""Task 3 - illustrative linking of school-level FSA results to a "PISA-equivalent" score.

    python3 research/better_score.py   (first; produces research/school_scores.csv)
    python3 research/pisa_linking.py

Writes research/pisa_equivalents.csv and research/out/pisa_linking.json.

THIS IS A TRANSLATION, NOT A MEASUREMENT. No BC elementary student has a PISA score; PISA samples
15-year-olds in secondary schools. What we can say is: "a school whose average student sits at BC
student percentile p on the FSA would, if that relative standing carried over to age 15, correspond
to roughly X PISA points" - with heavy caveats on every step.

Every external number below is either sourced (URL) or labelled PLACEHOLDER/ASSUMPTION.
Direct downloads from cmec.ca, www2.gov.bc.ca and oecd.org were blocked in the sandbox; the
'via search' figures were read from web-search results that quote those documents and should be
checked against the original PDFs before publication.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm, spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import OUT, RES, load_fsa

# ============================================================== PISA 2022 REFERENCE FIGURES
SRC_OECD_V1 = "https://www.oecd.org/en/publications/2023/12/pisa-2022-results-volume-i_76772a36/full-report/how-did-countries-perform-in-pisa_dc514907.html"
SRC_OECD_INSIGHTS = "https://www.oecd.org/content/dam/oecd/en/publications/support-materials/2023/12/pisa-2022-results-volume-i_76772a36/PISA%202022%20Insights%20and%20Interpretations.pdf"
SRC_CMEC = "https://www.cmec.ca/Publications/Lists/Publications/Attachments/438/PISA-2022_Canadian_Report_EN.pdf"
SRC_TANDF = "https://www.tandfonline.com/doi/full/10.1080/0969594X.2026.2687498"
SRC_BC_SUM = "https://www2.gov.bc.ca/assets/gov/education/administration/kindergarten-to-grade-12/assessment/pisa_2022_bc_sum.pdf"
# means (math, reading, science); status: 'via search' = quoted in search results of the cited document
PISA_MEANS = {
    "British Columbia": dict(math=496, reading=511, science=519, src=f"math: CMEC {SRC_CMEC}; reading/science: {SRC_TANDF}", status="via search"),
    "Canada": dict(math=497, reading=507, science=515, src=SRC_OECD_V1, status="via search"),
    "OECD average": dict(math=472, reading=476, science=485, src=SRC_OECD_V1, status="via search"),
    "Singapore": dict(math=575, reading=543, science=561, src=SRC_OECD_V1, status="via search"),
    "Japan": dict(math=536, reading=516, science=547, src=SRC_OECD_V1, status="via search"),
    "Estonia": dict(math=510, reading=511, science=526, src=SRC_OECD_V1, status="via search"),
}
# ============================================================== PARAMETERS / ASSUMPTIONS (fiddle here)
BC_SD = dict(math=90.0, reading=100.0)   # PLACEHOLDER: BC student SD on PISA. OECD reports the average within-country
                                         # math SD as ~90 (SRC_OECD_INSIGHTS, via search); BC-specific SDs not retrieved.
BC_SD_UNCERT = 8.0                       # +/- SD (1 sigma) on the placeholder SD
BC_MEAN_SE = 4.0                         # PLACEHOLDER 1-sigma uncertainty of BC means (provincial PISA SEs are typically a few points)
COMPARATOR_SD = 90.0                     # PLACEHOLDER student SD used for "percentile within country X" illustrations
LINK_METHOD = "student_z"                # "student_z": PISA = mu + rho*theta*sigma   (theta in student-SD units)
                                         # "school_equipercentile": map the school's percentile among BC schools onto a
                                         #  normal BC PISA school-mean distribution with SD sigma*sqrt(ICC_PISA)
ICC_PISA = 0.12                          # PLACEHOLDER between-school share of PISA variance for BC/Canada. A secondary
                                         # source (via search) says ~90% of Canada's variance is within schools (=> ~0.10);
                                         # the OECD-average share is ~0.3. Unverified - vary it.
ICC_PISA_RANGE = (0.08, 0.20)            # uniform range used in the Monte-Carlo
RHO = None                               # persistence of a school's relative standing from FSA to age-15 PISA.
                                         # None = use the empirical G4 -> G7 same-cohort school correlation from the FSA
                                         # open data (an optimistic upper bound: same test family, 3 years, no
                                         # elementary->secondary mixing).
RHO_DISCOUNT = (0.75, 1.0)               # ASSUMPTION: multiply the empirical rho by U(a,b) for extra construct/age gap
N_MC = 4000
EXAMPLES = ["Westcot", "Highlands Elementary|North Vancouver", "Norgate", "Ridgeway", "Cleveland", "Queen Mary",
            "Lynn Valley", "Montroyal", "Ecole Cedardale", "Larson"]
SEED = 11
# ==============================================================
rng = np.random.default_rng(SEED)
R: dict = {"sources": {k: v for k, v in PISA_MEANS.items()}}

S = pd.read_csv(RES / "school_scores.csv", dtype={"mincode": str, "bcgw_id": str})

# ---------------------------------------------------------------- empirical anchors from FSA open data
fsa = load_fsa()
fsa = fsa[fsa.AVG_SCORE.notna() & (fsa.N_W >= 10)]
# FSA school-level ICC (between-school share of student variance), pooled-estimate version from better_score
bs = json.loads((OUT / "better_score.json").read_text())
icc_fsa = {"math": bs["eb"]["num"]["tau2"] / (1 + bs["eb"]["num"]["tau2"]),
           "reading": bs["eb"]["lit"]["tau2"] / (1 + bs["eb"]["lit"]["tau2"])}
R["icc_fsa_persistent"] = icc_fsa
# same-cohort persistence: school G4 mean in year t vs G7 mean in year t+3 (same children, mostly)
rhos = {}
for dom, code in [("reading", "Lit"), ("math", "Num")]:
    vals = []
    for t in [2022, 2023]:
        a = fsa[(fsa.YEAR == t) & (fsa.TEST == f"G4_{code}")].set_index("SCHOOL_NUMBER").AVG_SCORE
        b = fsa[(fsa.YEAR == t + 3) & (fsa.TEST == f"G7_{code}")].set_index("SCHOOL_NUMBER").AVG_SCORE
        j = pd.concat([a, b], axis=1, keys=["a", "b"]).dropna()
        vals.append((np.corrcoef(j.a, j.b)[0, 1], len(j)))
    r_obs = float(np.average([v[0] for v in vals], weights=[v[1] for v in vals]))
    rel = 0.90   # single-year reliability of a school mean (research/out/fraser_review.json: 0.89-0.93)
    rhos[dom] = dict(observed=r_obs, disattenuated=min(r_obs / rel, 1.0), n=int(sum(v[1] for v in vals)))
R["g4_to_g7_same_cohort_corr"] = rhos


# ---------------------------------------------------------------- linking
def link(theta, theta_sd, dom, mc=True, method=None, icc_pisa=None):
    """theta: school posterior mean in BC-FSA student-SD units. Returns (point, lo90, hi90)."""
    mu = PISA_MEANS["British Columbia"][dom]
    rho0 = rhos[dom]["disattenuated"] if RHO is None else RHO
    icc_f = icc_fsa[dom]
    method = method or LINK_METHOD
    if not mc:
        sig = BC_SD[dom]
        if method == "student_z":
            return mu + rho0 * theta * sig
        return mu + rho0 * theta / np.sqrt(icc_f) * sig * np.sqrt(icc_pisa or ICC_PISA)
    n = N_MC
    th = theta + theta_sd * rng.standard_normal(n)
    sig = BC_SD[dom] + BC_SD_UNCERT * rng.standard_normal(n)
    m = mu + BC_MEAN_SE * rng.standard_normal(n)
    rho = rho0 * rng.uniform(*RHO_DISCOUNT, n)
    if LINK_METHOD == "student_z":
        x = m + rho * th * sig
    else:
        icc = rng.uniform(*ICC_PISA_RANGE, n)
        x = m + rho * th / np.sqrt(icc_f) * sig * np.sqrt(icc)
    return np.median(x), np.quantile(x, .05), np.quantile(x, .95)


rows = []
for r in S.itertuples():
    rec = dict(school_name=r.school_name, city=r.city, bcgw_id=r.bcgw_id, mincode=r.mincode, sector=r.sector,
               fraser_rating=r.fraser_rating, fraser_pct=r.fraser_pct, our_pct=r.pct,
               student_pctile_lit=round(100 * norm.cdf(r.lit_est), 1) if pd.notna(r.lit_est) else np.nan,
               student_pctile_num=round(100 * norm.cdf(r.num_est), 1) if pd.notna(r.num_est) else np.nan,
               flags=r.flags)
    for dom, col in [("math", "num"), ("reading", "lit")]:
        th = getattr(r, f"{col}_est")
        if pd.isna(th):
            continue
        sd = (getattr(r, f"{col}_hi90") - getattr(r, f"{col}_lo90")) / (2 * 1.645)
        p, lo, hi = link(th, sd, dom)
        rec.update({f"pisa_{dom}": round(p), f"pisa_{dom}_lo90": round(lo), f"pisa_{dom}_hi90": round(hi),
                    f"pisa_{dom}_point_no_mc": round(link(th, 0, dom, mc=False)),
                    # sensitivity: school-level equipercentile with the PISA between-school share at its range ends
                    f"pisa_{dom}_schooleq_icc_lo": round(link(th, 0, dom, mc=False, method="school_equipercentile",
                                                              icc_pisa=ICC_PISA_RANGE[0])),
                    f"pisa_{dom}_schooleq_icc_hi": round(link(th, 0, dom, mc=False, method="school_equipercentile",
                                                              icc_pisa=ICC_PISA_RANGE[1]))})
    rows.append(rec)
P = pd.DataFrame(rows)


def nearest_system(score, dom):
    cands = {k: v[dom] for k, v in PISA_MEANS.items()}
    return min(cands, key=lambda k: abs(cands[k] - score))


P["math_nearest_system_mean"] = P.pisa_math.map(lambda s: nearest_system(s, "math") if pd.notna(s) else None)
P["reading_nearest_system_mean"] = P.pisa_reading.map(lambda s: nearest_system(s, "reading") if pd.notna(s) else None)
P.to_csv(RES / "pisa_equivalents.csv", index=False)

# spread of linked school means vs comparators
R["linked_school_mean_distribution"] = {dom: dict(p10=float(P[f"pisa_{dom}"].quantile(.1)), median=float(P[f"pisa_{dom}"].median()),
                                                  p90=float(P[f"pisa_{dom}"].quantile(.9)),
                                                  max=float(P[f"pisa_{dom}"].max()), min=float(P[f"pisa_{dom}"].min()))
                                        for dom in ["math", "reading"]}
R["median_interval_width"] = {dom: float((P[f"pisa_{dom}_hi90"] - P[f"pisa_{dom}_lo90"]).median()) for dom in ["math", "reading"]}
R["share_math_above_singapore_mean"] = float((P.pisa_math >= PISA_MEANS["Singapore"]["math"]).mean())
R["share_math_above_japan_mean"] = float((P.pisa_math >= PISA_MEANS["Japan"]["math"]).mean())
R["share_math_below_oecd_mean"] = float((P.pisa_math < PISA_MEANS["OECD average"]["math"]).mean())

# "students resembling BC's top X%": PISA score at BC student percentile p, and where it sits elsewhere
tbl = []
for p in [50, 75, 90, 95]:
    row = {"BC student percentile": p}
    for dom in ["math", "reading"]:
        s = PISA_MEANS["British Columbia"][dom] + norm.ppf(p / 100) * BC_SD[dom]
        row[f"{dom}_score"] = round(s)
        for c in ["OECD average", "Singapore", "Japan", "Estonia"]:
            row[f"{dom}_pctile_in_{c}"] = round(100 * norm.cdf((s - PISA_MEANS[c][dom]) / COMPARATOR_SD), 0)
    tbl.append(row)
R["student_percentile_table"] = tbl

# worked examples
ex = []
for pat in EXAMPLES:
    name, _, city = pat.partition("|")
    q = P[P.school_name.str.contains(name, case=False, na=False)]
    if city:
        q = q[q.city.str.contains(city, case=False, na=False)]
    q = q[q.city.isin(["West Vancouver", "North Vancouver"])] if len(q) > 1 else q
    for r in q.itertuples():
        ex.append({k: getattr(r, k) for k in ["school_name", "city", "fraser_rating", "fraser_pct", "our_pct",
                                              "student_pctile_num", "student_pctile_lit", "pisa_math", "pisa_math_lo90",
                                              "pisa_math_hi90", "pisa_math_schooleq_icc_lo", "pisa_math_schooleq_icc_hi", "pisa_reading", "pisa_reading_lo90", "pisa_reading_hi90",
                                              "math_nearest_system_mean", "flags"]})
R["examples"] = ex
R["params"] = dict(BC_SD=BC_SD, LINK_METHOD=LINK_METHOD, ICC_PISA=ICC_PISA, ICC_PISA_RANGE=ICC_PISA_RANGE,
                   RHO=RHO, RHO_DISCOUNT=RHO_DISCOUNT, BC_MEAN_SE=BC_MEAN_SE, BC_SD_UNCERT=BC_SD_UNCERT)
(OUT / "pisa_linking.json").write_text(json.dumps(R, indent=1, default=lambda o: None if pd.isna(o) else (float(o) if isinstance(o, np.generic) else str(o))))
print(json.dumps({k: v for k, v in R.items() if k != "sources"}, indent=1, default=lambda o: None if pd.isna(o) else (float(o) if isinstance(o, np.generic) else str(o))))
