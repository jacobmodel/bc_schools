"""Task 2 - an empirical-Bayes school score from the raw BC FSA open data (BC Data Catalogue).

    python3 research/better_score.py           (from /home/user/bc-catchments)

Outputs
  research/school_scores.csv           one row per school (MINCODE), keyed by name + city (+ BCGW id)
  research/out/better_score.json        headline numbers (correlation with Fraser, movers, parameters)

Model (per school s and domain D in {Literacy, Numeracy}):
  d_j  = (school mean - province mean) / province student SD,   for each grade x year j in the window
  d_j  = theta_sD + eta_j + e_j,   e_j ~ N(0, v_j = (school SD / prov SD)^2 / n_j)   (student sampling)
                                    eta_j ~ N(0, OMEGA2)  (cohort/year shock; estimated from data)
  theta_sD ~ N(prior mean, TAU2)                          (between-school spread; estimated from data)
  -> precision-weighted school mean, shrunk toward the prior mean; normal posterior.
Units: student standard deviations relative to the BC average student (0 = BC average, +0.5 = half a
student SD above). Phi(theta) = percentile of the BC student distribution at which the school's
*average* student sits.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm, spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (OUT, RES, load_fsa, province_stats, match_fsa_to_bcgw, load_fraser, sei_for_points)

# ============================================================== PARAMETERS (fiddle here)
YEARS = [2022, 2023, 2024, 2025, 2026]  # FSA 2021/22 .. 2025/26 (comparable Literacy/Numeracy series)
HALFLIFE_YEARS = 4.0          # recency weighting: an observation k years old gets weight 0.5**(k/HALFLIFE); None = equal
PRIOR_GROUP = "none"          # "none": shrink to the BC mean; "sector": shrink public/independent to their own means
PRIOR_STRENGTH = 1.0          # 1 = empirical-Bayes estimate of TAU2; 2 = twice as much shrinkage; 0.5 = half
OMEGA2_OVERRIDE = None        # transient cohort variance (student-SD^2); None = estimate from data
MIN_WRITERS = 30              # minimum total writer-tests in the window to be scored
EXCLUDE_DL = True             # drop distributed-learning / online schools (not catchment schools)
CORR_LIT_NUM_ERR = 0.6        # assumed correlation of Lit & Num posterior errors (same students) for the overall score
NONWRITER_SHIFT_SD = -0.5     # ASSUMPTION for the sensitivity column: non-writers would score this many SD below writers' mean
NONPART_FLAG = 0.40           # flag schools where more than this share of expected tests were not written
TOP_SHARE = 0.20              # "top 20%" for P(top)
N_DRAWS = 4000
SES_ADJUST = True             # add an SES-adjusted column (public schools; CHSA socio-economic index)
SEED = 7
# ==============================================================
rng = np.random.default_rng(SEED)
P: dict = {k: v for k, v in dict(globals()).items() if k.isupper() and not k.startswith("_")}

fsa = load_fsa()
fsa = fsa[fsa.YEAR.isin(YEARS)]
ps = province_stats().set_index(["YEAR", "TEST"])
DL_PAT = r"(?i)\bDL\b|online|distributed|virtual|homelinks|\.ca\b|e-?learning|learning cent|heritage christian online|ASCEND|SelfDesign|global ed|open door|connect"
schools = fsa.groupby("SCHOOL_NUMBER").agg(fsa_name=("SCHOOL_NAME", "last"), sector=("PUBLIC_OR_INDEPENDENT", "last"),
                                           district=("DISTRICT_NAME", "last"))
schools["is_dl"] = schools.fsa_name.str.contains(DL_PAT, regex=True)

# ---------------------------------------------------------------- observation table
d = fsa[fsa.AVG_SCORE.notna() & (fsa.N_W > 0)].copy()
mu = np.array([ps.loc[(y, t), "AVG_SCORE"] for y, t in zip(d.YEAR, d.TEST)])
sd = np.array([ps.loc[(y, t), "STDEV_SCORE"] for y, t in zip(d.YEAR, d.TEST)])
d["y"] = (d.AVG_SCORE - mu) / sd
d["v"] = (d.STDEV_SCORE.clip(lower=0.4 * sd) / sd) ** 2 / d.N_W
d["DOMAIN"] = d.FSA_SKILL_CODE
age = max(YEARS) - d.YEAR
d["w_rec"] = 1.0 if HALFLIFE_YEARS is None else 0.5 ** (age / HALFLIFE_YEARS)
# proficiency (on-track + extending) on the logit scale, with emerging counts de-masked where possible
cut = np.array([ps.loc[(y, t), "CUT_EMERG"] for y, t in zip(d.YEAR, d.TEST)])
p_norm = norm.cdf((cut - d.AVG_SCORE) / d.STDEV_SCORE.clip(lower=30))
d["EMERG"] = d.NUMBER_EMERGING.fillna((p_norm * d.N_W).clip(d.NUMBER_EMERGING_LO, d.NUMBER_EMERGING_HI))
d["emerg_imputed"] = d.NUMBER_EMERGING.isna()
pp = ((d.N_W - d.EMERG + 0.5) / (d.N_W + 1)).clip(0.01, 0.99)
d["yp"] = np.log(pp / (1 - pp))
d["vp"] = 1 / ((d.N_W + 1) * pp * (1 - pp))
d = d.join(schools, on="SCHOOL_NUMBER")
if EXCLUDE_DL:
    d = d[~d.is_dl]


def eb(obs: pd.DataFrame, ycol: str, vcol: str, label: str):
    """Normal-normal empirical Bayes with a transient (cohort) component. Returns per-school posterior."""
    o = obs[[ycol, vcol, "w_rec", "SCHOOL_NUMBER", "sector"]].rename(columns={ycol: "y", vcol: "v"})
    # 1) OMEGA2 (transient) by moments: within-school dispersion beyond sampling noise
    if OMEGA2_OVERRIDE is None:
        g = o.groupby("SCHOOL_NUMBER")
        k = g.y.transform("size")
        m_ = g.y.transform("mean")
        oo = o[k >= 3]
        resid2 = ((oo.y - m_[k >= 3]) ** 2 * (k[k >= 3] / (k[k >= 3] - 1)))
        omega2 = max(float(resid2.mean() - oo.v.mean()), 0.0)
    else:
        omega2 = OMEGA2_OVERRIDE
    # 2) per-school precision-weighted mean (recency weight scales precision)
    o["prec"] = o.w_rec / (o.v + omega2)
    g = o.groupby("SCHOOL_NUMBER")
    th = (g.apply(lambda x: np.sum(x.prec * x.y)) / g.prec.sum()).rename("hat")
    V = (1 / g.prec.sum()).rename("V")
    s = pd.concat([th, V, g.sector.first()], axis=1)
    # 3) prior mean and TAU2 by moments over well-measured schools
    if PRIOR_GROUP == "sector":
        s["m0"] = s.groupby("sector").hat.transform(lambda x: np.average(x, weights=1 / s.loc[x.index, "V"]))
    else:
        s["m0"] = np.average(s.hat, weights=1 / s.V)
    big = s.V < s.V.quantile(0.75)
    tau2 = max(float(((s.hat - s.m0)[big] ** 2).mean() - s.V[big].mean()), 1e-4) / PRIOR_STRENGTH
    s["B"] = s.V / (s.V + tau2)                      # shrinkage factor (0 = none, 1 = all the way to prior)
    s["post"] = s.B * s.m0 + (1 - s.B) * s.hat
    s["post_sd"] = np.sqrt(1 / (1 / s.V + 1 / tau2))
    meta = dict(omega2=omega2, tau2=tau2, tau=np.sqrt(tau2), omega=np.sqrt(omega2),
                median_shrinkage=float(s.B.median()), n_schools=len(s))
    return s.add_prefix(label + "_"), meta


out, meta = [], {}
for D, lab in [("Literacy", "lit"), ("Numeracy", "num")]:
    od = d[d.DOMAIN == D]
    s1, m1 = eb(od, "y", "v", lab)
    s2, m2 = eb(od, "yp", "vp", lab + "P")
    out += [s1, s2]
    meta[lab] = m1; meta[lab + "_prof_logit"] = m2
S = pd.concat(out, axis=1)
S = S[[c for c in S.columns if not c.endswith("_sector")]]
# overall = mean of the two domains
r = CORR_LIT_NUM_ERR
S["overall"] = S[["lit_post", "num_post"]].mean(axis=1)
S["overall_sd"] = np.sqrt((S.lit_post_sd ** 2 + S.num_post_sd ** 2 + 2 * r * S.lit_post_sd * S.num_post_sd) / 4)
S.loc[S.lit_post.isna() | S.num_post.isna(), "overall_sd"] = S[["lit_post_sd", "num_post_sd"]].max(axis=1)

# writers, years, grades, participation
agg = fsa[fsa.SCHOOL_NUMBER.isin(S.index)].groupby("SCHOOL_NUMBER")
S["n_writer_tests"] = agg.N_W.sum()
S["n_years"] = agg.YEAR.nunique()
S["grades"] = agg.GRADE.agg(lambda x: "+".join(sorted(set(g.lstrip("0") for g in x))))
unk = fsa.NUMBER_UNKNOWN.fillna((fsa.NUMBER_UNKNOWN_LO + fsa.NUMBER_UNKNOWN_HI) / 2)
expd = fsa.NUMBER_EXPECTED_WRITERS.fillna(fsa.N_W + unk)
S["nonpart_rate"] = unk.groupby(fsa.SCHOOL_NUMBER).sum() / expd.groupby(fsa.SCHOOL_NUMBER).sum()
S["share_emerging_imputed"] = d.groupby("SCHOOL_NUMBER").emerg_imputed.mean()
S = S[S.n_writer_tests >= MIN_WRITERS].join(schools)

# ---------------------------------------------------------------- rank uncertainty by simulation
mu_, sd_ = S.overall.to_numpy(), S.overall_sd.to_numpy()
draws = mu_[None, :] + sd_[None, :] * rng.standard_normal((N_DRAWS, len(S)))
ranks = (-draws).argsort(1).argsort(1) + 1
n = len(S)
S["rank"] = pd.Series(-mu_, index=S.index).rank(method="min").astype(int)
S["rank_lo90"] = np.quantile(ranks, 0.05, axis=0).astype(int)
S["rank_hi90"] = np.quantile(ranks, 0.95, axis=0).astype(int)
S["pct"] = 100 * (n - S["rank"]) / (n - 1)
S["p_top20"] = (ranks <= TOP_SHARE * n).mean(0)

# ---------------------------------------------------------------- non-participation sensitivity (ASSUMPTION)
# all-students mean = (1-q)*writers' mean + q*(writers' mean + shift) = writers' mean + q*shift
S["overall_if_nonwriters_lower"] = S.overall + S.nonpart_rate * NONWRITER_SHIFT_SD

# ---------------------------------------------------------------- link to BCGW + Fraser
m = match_fsa_to_bcgw(S.reset_index()[["SCHOOL_NUMBER", "fsa_name", "sector"]]
                      .rename(columns={"fsa_name": "SCHOOL_NAME", "sector": "PUBLIC_OR_INDEPENDENT"}))
m = m.set_index("SCHOOL_NUMBER")
S = S.join(m[["bcgw_id", "bcgw_name", "city", "lat", "lon", "efi", "fraser"]])
for k in ["name", "rating", "rating5", "pct", "pct5", "rank"]:
    S["fraser_" + k] = S.fraser.map(lambda f: f.get(k) if isinstance(f, dict) else np.nan)
S = S.drop(columns="fraser")

# ---------------------------------------------------------------- optional SES adjustment
ses_meta = None
if SES_ADJUST:
    sei = sei_for_points(S.lat.to_numpy(), S.lon.to_numpy()); sei.index = S.index
    S = S.join(sei)
    pub = S[(S.sector == "Public School") & S.sei.notna()]
    X = np.c_[np.ones(len(pub)), pub.sei]
    wts = 1 / (pub.overall_sd ** 2 + 0.01)
    beta = np.linalg.lstsq(X * np.sqrt(wts.to_numpy())[:, None], pub.overall * np.sqrt(wts), rcond=None)[0]
    pred = beta[0] + beta[1] * S.sei
    S["overall_ses_adj"] = np.where(S.sector == "Public School", S.overall - pred, np.nan)
    resid = pub.overall - (beta[0] + beta[1] * pub.sei)
    ses_meta = dict(slope_per_10_sei_points=float(10 * beta[1]), intercept=float(beta[0]),
                    r2=float(1 - resid.var() / pub.overall.var()), n_public=len(pub),
                    sei_sd_public=float(pub.sei.std()))

# ---------------------------------------------------------------- headline comparisons
F = S[S.fraser_rating.notna()].copy()
F["our_pct_in_fraser_set"] = 100 * (F.overall.rank() - 1) / (len(F) - 1)
F["fr_pct_in_set"] = 100 * (F.fraser_rating.rank() - 1) / (len(F) - 1)
F["move"] = F.our_pct_in_fraser_set - F.fr_pct_in_set
res = dict(params={k: (v if not isinstance(v, (np.floating,)) else float(v)) for k, v in P.items()},
           eb=meta, n_scored=len(S), n_matched_fraser=len(F),
           spearman_overall_vs_fraser_rating=float(spearmanr(F.overall, F.fraser_rating)[0]),
           spearman_overall_vs_fraser_rating5=float(spearmanr(F.dropna(subset=["fraser_rating5"]).overall,
                                                             F.dropna(subset=["fraser_rating5"]).fraser_rating5)[0]),
           spearman_lit_vs_num=float(spearmanr(S.lit_post, S.num_post, nan_policy="omit")[0]),
           spearman_score_vs_proficiency=float(spearmanr(S.lit_post, S.litP_post, nan_policy="omit")[0]),
           median_overall_sd=float(S.overall_sd.median()),
           median_rank_interval_width=float((S.rank_hi90 - S.rank_lo90).median()),
           n_p_top20_gt_0_9=int((S.p_top20 > 0.9).sum()), n_p_top20_between_0_1_0_9=int(S.p_top20.between(0.1, 0.9).sum()),
           ses=ses_meta,
           abs_move_median=float(F.move.abs().median()), abs_move_p90=float(F.move.abs().quantile(.9)))
if SES_ADJUST:
    pubF = F[F.sector == "Public School"].dropna(subset=["overall_ses_adj"])
    res["spearman_ses_adj_vs_fraser_public"] = float(spearmanr(pubF.overall_ses_adj, pubF.fraser_rating)[0])
cols_m = ["fsa_name", "city", "sector", "fraser_rating", "fr_pct_in_set", "our_pct_in_fraser_set", "move",
          "n_writer_tests", "nonpart_rate", "overall", "overall_sd"]
res["n_flag_high_nonpart"] = int((S.nonpart_rate > NONPART_FLAG).sum())
res["nonpart_by_district_top10"] = (S[S.sector == "Public School"].groupby("district").nonpart_rate.median()
                                    .sort_values(ascending=False).head(10).round(3).to_dict())
Fl = F[F.nonpart_rate <= NONPART_FLAG]
res["spearman_overall_vs_fraser_rating_excl_high_nonpart"] = float(spearmanr(Fl.overall, Fl.fraser_rating)[0])
res["abs_move_median_excl_high_nonpart"] = float(Fl.move.abs().median())
res["biggest_up_all"] = F.nlargest(12, "move")[cols_m].round(3).to_dict("records")
res["biggest_up"] = Fl.nlargest(12, "move")[cols_m].round(3).to_dict("records")
res["biggest_down"] = Fl.nsmallest(12, "move")[cols_m].round(3).to_dict("records")
(OUT / "better_score.json").write_text(json.dumps(res, indent=1, default=lambda o: float(o) if isinstance(o, np.generic) else str(o)))

# ---------------------------------------------------------------- CSV
z90 = 1.645
o = pd.DataFrame(index=S.index)
o["school_name"] = S.bcgw_name.fillna(S.fsa_name)
o["city"] = S.city
o["bcgw_id"] = S.bcgw_id
o["mincode"] = S.index
o["fsa_name"] = S.fsa_name
o["sector"] = S.sector
o["grades"] = S.grades
o["n_years"] = S.n_years
o["n_writer_tests"] = S.n_writer_tests.round(0).astype(int)
o["nonpart_rate"] = S.nonpart_rate.round(3)
for lab in ["lit", "num"]:
    o[f"{lab}_est"] = S[f"{lab}_post"].round(3)
    o[f"{lab}_lo90"] = (S[f"{lab}_post"] - z90 * S[f"{lab}_post_sd"]).round(3)
    o[f"{lab}_hi90"] = (S[f"{lab}_post"] + z90 * S[f"{lab}_post_sd"]).round(3)
    o[f"{lab}_shrinkage"] = S[f"{lab}_B"].round(3)
    lp, ls = S[f"{lab}P_post"], S[f"{lab}P_post_sd"]
    o[f"{lab}_pct_ontrack_est"] = (100 / (1 + np.exp(-lp))).round(1)
    o[f"{lab}_pct_ontrack_lo90"] = (100 / (1 + np.exp(-(lp - z90 * ls)))).round(1)
    o[f"{lab}_pct_ontrack_hi90"] = (100 / (1 + np.exp(-(lp + z90 * ls)))).round(1)
o["overall_est"] = S.overall.round(3)
o["overall_lo90"] = (S.overall - z90 * S.overall_sd).round(3)
o["overall_hi90"] = (S.overall + z90 * S.overall_sd).round(3)
o["overall_student_pctile"] = (100 * norm.cdf(S.overall)).round(1)
o["rank"] = S["rank"]
o["rank_lo90"] = S.rank_lo90
o["rank_hi90"] = S.rank_hi90
o["pct"] = S.pct.round(1)
o["p_top20"] = S.p_top20.round(3)
o["overall_if_nonwriters_lower"] = S.overall_if_nonwriters_lower.round(3)
if SES_ADJUST:
    o["chsa"] = S.chsa_name
    o["sei"] = S.sei.round(1)
    o["overall_ses_adj"] = S.overall_ses_adj.round(3)
o["flags"] = np.select([S.nonpart_rate > NONPART_FLAG, S.n_writer_tests < 100],
                       ["high_nonparticipation", "small_n"], "")
o["share_emerging_imputed"] = S.share_emerging_imputed.round(2)
o["fraser_name"] = S.fraser_name
o["fraser_rating"] = S.fraser_rating
o["fraser_rating5"] = S.fraser_rating5
o["fraser_pct"] = S.fraser_pct.round(1)
o = o.sort_values("rank")
o.to_csv(RES / "school_scores.csv", index=False)
print(json.dumps({k: v for k, v in res.items() if k not in ("biggest_up", "biggest_down", "params")}, indent=1, default=str))
print("\nbiggest up (excl. high non-participation):\n", Fl.nlargest(10, "move")[cols_m].round(2).to_string())
print("\nbiggest down:\n", Fl.nsmallest(10, "move")[cols_m].round(2).to_string())

# ---------------------------------------------------------------- figure: our score vs Fraser rating
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    (RES / "fig").mkdir(exist_ok=True)
    fig, ax = plt.subplots(figsize=(6.5, 5))
    hi = F.nonpart_rate > NONPART_FLAG
    ax.errorbar(F.fraser_rating[~hi], F.overall[~hi], yerr=1.645 * F.overall_sd[~hi], fmt="o", ms=2.5, lw=.4,
                alpha=.5, color="#3b6ea5", label=f"non-participation <= {NONPART_FLAG:.0%}")
    ax.scatter(F.fraser_rating[hi], F.overall[hi], s=9, color="#c0504d", label=f"non-participation > {NONPART_FLAG:.0%}")
    ax.set_xlabel("Fraser overall rating 2024/25"); ax.set_ylabel("EB school score (BC student SD units, 90% CI)")
    ax.legend(frameon=False, fontsize=8); ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(RES / "fig" / "eb_vs_fraser.png", dpi=130)
except Exception as e:  # pragma: no cover
    print("figure skipped:", e)
