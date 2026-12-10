"""Task 1 - quantitative checks on the Fraser Institute BC elementary Report Card 2026.

    python3 research/fraser_review.py            (from /home/user/bc-catchments)

Writes research/out/fraser_review.json, research/out/fraser_replication.csv and figures in research/fig/.
All tunable assumptions are in the PARAMETERS block. Anything marked ASSUMPTION is not from data.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import norm, spearmanr, pearsonr

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import (OUT, RES, FR_MU, FR_SIGMA, TESTS, fraser_rating_from_z, zscore, load_fsa,
                    province_stats, match_fsa_to_bcgw, load_fraser, sei_for_points)

# ============================================================== PARAMETERS
SEED = 20261208
N_SIM_REPS = 20                 # Monte-Carlo replications of the whole 1,032-school league table
FRASER_YEAR = 2025              # FSA school year 2024/25 = the year the 2026 Report Card ranks
MIN_N = 10                      # Fraser includes schools with >= 10 students in grade 4 and grade 7 (PDF p.10)
# Fraser weights (PDF p.20, Appendix step 4)
W_AVG, W_GAP_EACH, W_NW, W_BE = 0.45, 0.10, 0.10, 0.25
W_NOGAP = dict(avg=0.45, nw=0.20, be=0.35)        # used when no gender-gap result (PDF p.20)
# ASSUMPTIONS for the simulation (gender data are NOT in the open data set):
GENDER_EFFECT = {"Lit": 12.0, "Num": -3.0}        # true girls-minus-boys gap, IRT points, province-wide
GAP_TAU = 6.0                                     # true between-school SD of the gap, points
# ==============================================================

rng = np.random.default_rng(SEED)
FIG = RES / "fig"
FIG.mkdir(exist_ok=True)
R: dict = {}


def tieranks(rating):
    """Fraser-style competition ranks: ties share the best rank (1,1,1,4,...)."""
    r = pd.Series(rating)
    return r.rank(ascending=False, method="min").to_numpy()


def pct_from_rank(rank, n):
    return 100 * (n - rank) / (n - 1)


# -------------------------------------------------------------- 1. the published table itself
fr = load_fraser()
N = len(fr)
R["n_schools"] = N
R["rating_formula"] = dict(mu=FR_MU, sigma=FR_SIGMA, z_for_10=2.2, z_for_0=-3.29,
                           note="rating = mu + sigma*z, clipped (PDF p.20-21)")
R["rating_dist"] = dict(mean=fr.rating.mean(), sd=fr.rating.std(), n_10=int((fr.rating >= 10).sum()),
                        n_0=int((fr.rating <= 0).sum()),
                        expected_10_if_normal=float(N * (1 - norm.cdf(2.2))),
                        n_distinct_ratings=int(fr.rating.nunique()))
ties = fr.groupby("rating").size()
R["ties"] = dict(largest_tie_group=int(ties.max()), rating_of_largest=float(ties.idxmax()),
                 schools_sharing_rank_with_others=int((fr.groupby("rating")["rank"].transform("size") > 1).sum()),
                 median_tie_group_size_per_school=float(fr.groupby("rating")["rank"].transform("size").median()))
# percentile points per 0.1 rating step, by rating band
steps = (ties.sort_index(ascending=False).cumsum())
pct_by_rating = pd.Series(pct_from_rank(fr.groupby("rating")["rank"].min(), N))
band = {}
for lo, hi in [(0, 4), (4, 5), (5, 6), (6, 7), (7, 8), (8, 9), (9, 10.01)]:
    g = ties[(ties.index >= lo) & (ties.index < hi)]
    band[f"{lo}-{hi:g}"] = dict(schools_per_tenth=float(g.mean()),
                               pct_points_per_tenth=float(100 * g.mean() / (N - 1)))
R["pct_points_per_rating_step"] = band

both = fr.dropna(subset=["rank5"]).copy()
both["dpct"] = both.pct - both.pct5
a = both.dpct.abs()
R["rank_vs_rank5"] = dict(n=len(both), spearman_rating_rating5=float(spearmanr(both.rating, both.rating5)[0]),
                          mean_abs_dpct=float(a.mean()), median_abs_dpct=float(a.median()),
                          p75=float(a.quantile(.75)), p90=float(a.quantile(.9)),
                          share_gt10=float((a > 10).mean()), share_gt20=float((a > 20).mean()),
                          rms_dpct=float(np.sqrt((both.dpct ** 2).mean())))

# -------------------------------------------------------------- 2. open-data replication of the indicators
fsa = load_fsa()
ps = province_stats().set_index(["YEAR", "TEST"])
sch = fsa[["SCHOOL_NUMBER", "SCHOOL_NAME", "PUBLIC_OR_INDEPENDENT"]].drop_duplicates("SCHOOL_NUMBER")
m = match_fsa_to_bcgw(sch)
m["fr_rating"] = m.fraser.map(lambda f: f["rating"] if isinstance(f, dict) else np.nan)
m["fr_rating5"] = m.fraser.map(lambda f: f["rating5"] if isinstance(f, dict) else np.nan)
m["fr_name"] = m.fraser.map(lambda f: f["name"] if isinstance(f, dict) else None)


def est_emerging(df):
    """Emerging count per row: exact when published/deducible, else normal-approx from school mean & SD
    against the province 'emerging' cut, clipped to the masking bounds [LO, HI]."""
    cut = [ps.loc[(y, t), "CUT_EMERG"] for y, t in zip(df.YEAR, df.TEST)]
    p = norm.cdf((np.array(cut) - df.AVG_SCORE) / df.STDEV_SCORE.clip(lower=30))
    e = (p * df.N_W).clip(df.NUMBER_EMERGING_LO, df.NUMBER_EMERGING_HI)
    return df.NUMBER_EMERGING.fillna(e)


def indicators(year):
    d = fsa[(fsa.YEAR == year) & fsa.AVG_SCORE.notna() & (fsa.N_W >= MIN_N)].copy()
    d["EMERG"] = est_emerging(d)
    d["UNK"] = d.NUMBER_UNKNOWN.fillna((d.NUMBER_UNKNOWN_LO + d.NUMBER_UNKNOWN_HI) / 2)
    d["EXP"] = d.NUMBER_EXPECTED_WRITERS.fillna(d.N_W + d.UNK)
    w = d.pivot_table(index="SCHOOL_NUMBER", columns="TEST", values="AVG_SCORE")
    g = d.groupby("SCHOOL_NUMBER")
    out = w.assign(be=g.EMERG.sum() / g.N_W.sum(), nw=g.UNK.sum() / g.EXP.sum(),
                   n4=d[d.GRADE == "04"].groupby("SCHOOL_NUMBER").N_W.mean(),
                   n7=d[d.GRADE == "07"].groupby("SCHOOL_NUMBER").N_W.mean())
    return out


def fraser_composite_nogap(ind):
    """Fraser steps 1-5 without the gender-gap indicators (weights from PDF p.20 'no gender-gap' case)."""
    zs = pd.DataFrame({t: zscore(ind[t]) for t in ["G4_Lit", "G4_Num", "G7_Lit", "G7_Num"] if t in ind})
    zavg = zscore(zs.mean(axis=1, skipna=True))
    comp = W_NOGAP["avg"] * zavg - W_NOGAP["be"] * zscore(ind.be) - W_NOGAP["nw"] * zscore(ind.nw)
    return fraser_rating_from_z(zscore(comp))


rep = {}
for y in [2022, 2023, 2024, 2025, 2026]:
    ind = indicators(y)
    ind = ind[ind.G4_Lit.notna() & ind.G4_Num.notna()]             # Fraser needs G4 at least
    ind["rating_rep"] = fraser_composite_nogap(ind)
    rep[y] = ind
ind = rep[FRASER_YEAR].join(m.set_index("SCHOOL_NUMBER"), how="left").join(sch.set_index("SCHOOL_NUMBER"))
ok = ind.fr_rating.notna()
R["replication"] = dict(
    year="2024/25", n_matched=int(ok.sum()),
    spearman_rep_vs_fraser=float(spearmanr(ind.rating_rep[ok], ind.fr_rating[ok])[0]),
    pearson_rep_vs_fraser=float(pearsonr(ind.rating_rep[ok], ind.fr_rating[ok])[0]),
    r2=float(pearsonr(ind.rating_rep[ok], ind.fr_rating[ok])[0] ** 2),
    note="replicated without gender gaps, without Type-2 grade-7 attribution, emerging counts partly "
         "imputed (masking); residual = gender gap + those differences")
# what does each open-data indicator explain of the Fraser rating?
cols = {"G4_Lit": "avg G4 literacy", "G4_Num": "avg G4 numeracy", "G7_Lit": "avg G7 literacy",
        "G7_Num": "avg G7 numeracy", "be": "% below expectations (est.)", "nw": "% not written"}
R["indicator_spearman_with_fraser"] = {v: float(spearmanr(ind.loc[ok, k], ind.loc[ok, "fr_rating"],
                                                           nan_policy="omit")[0]) for k, v in cols.items()}
ind[["SCHOOL_NAME", "fr_name", "city", "fr_rating", "rating_rep", "G4_Lit", "G4_Num", "G7_Lit", "G7_Num",
     "be", "nw", "n4", "n7"]].to_csv(OUT / "fraser_replication.csv")

# year-to-year stability of the (no-gap) replicated rating, real data
yy = {}
for y in [2023, 2024, 2025, 2026]:
    a_, b_ = rep[y - 1].rating_rep, rep[y].rating_rep
    j = pd.concat([a_, b_], axis=1, keys=["a", "b"]).dropna()
    pa = pct_from_rank(tieranks(j.a), len(j)); pb = pct_from_rank(tieranks(j.b), len(j))
    yy[f"{y-1}->{y}"] = dict(n=len(j), spearman=float(spearmanr(j.a, j.b)[0]),
                             median_abs_dpct=float(np.median(np.abs(pa - pb))),
                             rms_dpct=float(np.sqrt(np.mean((pa - pb) ** 2))))
R["open_data_year_to_year_nogap"] = yy
# lag structure: if correlations do not decay with the lag, year-to-year movement is transient (noise
# from a parent's point of view: cohort + sampling), not lasting change in the school.
J = pd.concat({y: rep[y].rating_rep for y in rep}, axis=1)
R["open_data_lag_spearman_nogap"] = {f"lag{k}": float(np.nanmean([spearmanr(J[y], J[y + k], nan_policy="omit")[0]
                                                                  for y in J.columns if y + k in J.columns]))
                                     for k in range(1, 5)}
# 5-yr mean of replicated ratings vs last year (same construction as Fraser's rank vs rank5)
J5 = J.dropna()
p_last = pct_from_rank(tieranks(J5[2025] if 2025 in J5 else J5.iloc[:, -1]), len(J5))
p_5 = pct_from_rank(tieranks(J5[[2021 + i for i in range(1, 6) if 2021 + i <= 2025]].mean(axis=1)), len(J5))
L = R["open_data_lag_spearman_nogap"]
c0 = L["lag1"] + (L["lag1"] - L["lag4"]) / 3          # linear extrapolation of the slow decay to lag 0
T_share = 1 - c0
obs_ratio = float((both.rating - both.rating5).var() / both.rating.var())
R["transient_decomposition"] = dict(
    persistent_corr_extrapolated_lag0=c0, transient_share_of_single_year_variance=T_share,
    predicted_var_ratio_rating_minus_rating5_if_all_transient=0.8 * T_share,
    observed_var_ratio_rating_minus_rating5=obs_ratio,
    note="x_t = P + T_t: var(x_t - mean of 5 yrs)/var(x_t) = 0.8*T. If predicted >= observed, the published "
         "rank-vs-rank5 movement is fully consistent with transient (cohort + sampling) variation.")
R["open_data_last_vs_mean_2022_2025_nogap"] = dict(n=len(J5), rms_dpct=float(np.sqrt(np.mean((p_last - p_5) ** 2))),
                                                   median_abs_dpct=float(np.median(np.abs(p_last - p_5))))

# -------------------------------------------------------------- 3. reliability of school means (real data)
rel = {}
for t in ["G4_Lit", "G4_Num", "G7_Lit", "G7_Num"]:
    d = fsa[(fsa.TEST == t) & fsa.AVG_SCORE.notna() & (fsa.N_W >= 10)]
    rr = []
    for y, g in d.groupby("YEAR"):
        tot = g.AVG_SCORE.var()
        samp = (g.STDEV_SCORE ** 2 / g.N_W).mean()
        rr.append(dict(year=y, between_var_obs=tot, sampling_var=samp, true_var=tot - samp,
                       reliability=1 - samp / tot, within_sd=float(np.sqrt((g.STDEV_SCORE ** 2).mean())),
                       icc=(tot - samp) / ((tot - samp) + (g.STDEV_SCORE ** 2).mean()),
                       median_n=float(g.N_W.median())))
    rr = pd.DataFrame(rr)
    piv = d.pivot_table(index="SCHOOL_NUMBER", columns="YEAR", values="AVG_SCORE")
    adj = [spearmanr(piv[y], piv[y + 1], nan_policy="omit")[0] for y in piv.columns[:-1]]
    rel[t] = dict(true_between_sd=float(np.sqrt(rr.true_var.mean())), obs_between_sd=float(np.sqrt(rr.between_var_obs.mean())),
                  within_sd=float(rr.within_sd.mean()), reliability_single_year=float(rr.reliability.mean()),
                  icc_school_level=float(rr.icc.mean()), median_n=float(rr.median_n.median()),
                  adjacent_year_spearman=float(np.mean(adj)))
R["school_mean_reliability"] = rel

# -------------------------------------------------------------- 4. selection: sector, French immersion, size, SES
ind["sector"] = ind.PUBLIC_OR_INDEPENDENT
sel = {}
for s_, g in ind.groupby("sector"):
    sel[s_] = dict(n=len(g), mean_not_written=float(g.nw.mean()), median_not_written=float(g.nw.median()),
                   mean_fraser_rating=float(g.fr_rating.mean()), n_rated=int(g.fr_rating.notna().sum()))
top100 = fr.nsmallest(100, "rank", keep="all")
sch_names = m.dropna(subset=["fr_name"]).set_index("fr_name")
R["selection_sector"] = sel
R["corr_not_written_vs_mean_score"] = float(spearmanr(ind.nw, ind[["G4_Lit", "G4_Num"]].mean(axis=1),
                                                      nan_policy="omit")[0])
R["corr_not_written_vs_fraser_rating"] = float(spearmanr(ind.nw[ok], ind.fr_rating[ok])[0])
pub = ind[(ind.sector == "Public School") & ok]
R["french_immersion_public"] = dict(
    efi_mean_rating=float(pub[pub.efi == True].fr_rating.mean()), n_efi=int((pub.efi == True).sum()),
    non_efi_mean_rating=float(pub[pub.efi == False].fr_rating.mean()), n_non=int((pub.efi == False).sum()))
# small-school extremes: are small cohorts over-represented in top/bottom deciles?
ok2 = ind[ok].copy()
ok2["n"] = ok2[["n4", "n7"]].mean(axis=1)
ok2["dec"] = pd.qcut(ok2.fr_rating.rank(method="first"), 10, labels=False)
R["size_by_fraser_decile_median_writers"] = ok2.groupby("dec").n.median().round(1).to_dict()
both_m = ok2.dropna(subset=["fr_rating5"]).copy()
both_m["absd"] = (both_m.fr_rating - both_m.fr_rating5).abs()
both_m["size_q"] = pd.qcut(both_m.n, 4, labels=["Q1 smallest", "Q2", "Q3", "Q4 largest"])
R["abs_rating_minus_rating5_by_size_quartile"] = both_m.groupby("size_q", observed=True).absd.mean().round(3).to_dict()

# SES: Fraser rating vs CHSA socio-economic index (point in polygon of school location)
sei = sei_for_points(ind.lat.to_numpy(), ind.lon.to_numpy())
sei.index = ind.index
ind = ind.join(sei)
for s_ in ["Public School", "Independent School"]:
    g = ind[(ind.sector == s_) & ok & ind.sei.notna()]
    R[f"spearman_fraser_vs_SEI_{s_.split()[0].lower()}"] = dict(n=len(g), rho=float(spearmanr(g.fr_rating, g.sei)[0]),
                                                               r2_linear=float(pearsonr(g.fr_rating, g.sei)[0] ** 2))

# -------------------------------------------------------------- 5. student-level simulation of the Fraser procedure
# true school-mean covariance across the 4 tests, from data: cov(observed means) - diag(sampling var)
d25 = fsa[(fsa.YEAR == FRASER_YEAR) & fsa.AVG_SCORE.notna() & (fsa.N_W >= MIN_N)]
W = d25.pivot_table(index="SCHOOL_NUMBER", columns="TEST", values="AVG_SCORE")[["G4_Lit", "G4_Num", "G7_Lit", "G7_Num"]].dropna()
SE2 = (d25.assign(se2=d25.STDEV_SCORE ** 2 / d25.N_W).pivot_table(index="SCHOOL_NUMBER", columns="TEST", values="se2")
       .reindex(W.index)[W.columns])
cov_true = W.cov().to_numpy() - np.diag(SE2.mean().to_numpy())
mean_true = W.mean().to_numpy()
within_sd = d25.groupby("TEST").STDEV_SCORE.median()[W.columns].to_numpy()
cuts = np.array([ps.loc[(FRASER_YEAR, t), "CUT_EMERG"] for t in W.columns])
# cohort sizes & non-participation from the real Fraser-matched schools (type 1 & 2)
pool = ind[ok][["n4", "n7", "nw"]].copy()
pool["n7"] = pool.n7.fillna(pool.n4)          # type-2: grade-7 attribution exists in Fraser's data
pool = pool.dropna()
R["sim_inputs"] = dict(true_between_sd=dict(zip(W.columns, np.sqrt(np.diag(cov_true)).round(1))),
                       within_sd=dict(zip(W.columns, within_sd.round(1))), cuts=dict(zip(W.columns, cuts.round(1))),
                       cohort_n4_median=float(pool.n4.median()), cohort_n7_median=float(pool.n7.median()),
                       true_corr=np.round(cov_true / np.sqrt(np.outer(np.diag(cov_true), np.diag(cov_true))), 3).tolist())
NS = N
GSIGN = np.array([GENDER_EFFECT["Lit"], GENDER_EFFECT["Num"], GENDER_EFFECT["Lit"], GENDER_EFFECT["Num"]])


def draw_schools():
    idx = rng.integers(0, len(pool), NS)
    p = pool.iloc[idx]
    mu = rng.multivariate_normal(mean_true, cov_true, NS)
    gap = GSIGN[None, :] + rng.normal(0, GAP_TAU, (NS, 1)) * np.array([1, 0, 1, 0])[None, :] \
        + rng.normal(0, GAP_TAU, (NS, 1)) * np.array([0, 1, 0, 1])[None, :]
    nexp = np.stack([p.n4, p.n4, p.n7, p.n7], 1) / (1 - p.nw.to_numpy()[:, None])
    return dict(mu=mu, gap=gap, nexp=np.round(nexp).astype(int).clip(5), nw=p.nw.to_numpy())


def one_year(S):
    """Simulate students and compute Fraser indicators + rating for all schools (one sitting)."""
    avg = np.zeros((NS, 4)); gapobs = np.full((NS, 2), np.nan)
    em = np.zeros(NS); wr = np.zeros(NS); unk = np.zeros(NS); expd = np.zeros(NS)
    for k in range(4):
        ne = S["nexp"][:, k]
        nw_ = rng.binomial(ne, S["nw"])
        nwr = np.maximum(ne - nw_, 2)
        girls = rng.binomial(nwr, 0.5)
        for i in range(NS):
            sc = rng.normal(S["mu"][i, k], within_sd[k], nwr[i])
            g = np.arange(nwr[i]) < girls[i]
            sc[g] += S["gap"][i, k] / 2; sc[~g] -= S["gap"][i, k] / 2
            avg[i, k] = sc.mean()
            em[i] += (sc < cuts[k]).sum()
            if k >= 2 and 0 < girls[i] < nwr[i]:
                gapobs[i, k - 2] = abs(sc[g].mean() - sc[~g].mean())
        wr += nwr; unk += nw_; expd += ne
    be, nwr_ = em / wr, unk / expd
    zavg = zscore(np.mean([zscore(avg[:, k]) for k in range(4)], 0))
    zg = np.nan_to_num(np.stack([zscore(gapobs[:, 0]), zscore(gapobs[:, 1])], 1))   # single-sex: gap z = 0
    comp = W_AVG * zavg - W_BE * zscore(be) - W_NW * zscore(nwr_) - W_GAP_EACH * zg[:, 0] - W_GAP_EACH * zg[:, 1]
    rating = fraser_rating_from_z(zscore(comp))
    return dict(rating=rating, avg=avg, gap=gapobs, be=be, nw=nwr_, zavg=zavg, comp=comp)


def true_rating(S):
    """Infinite-cohort ('true') rating: indicators at their expected values."""
    from scipy.stats import norm as N_
    avg = S["mu"]
    be = np.mean([N_.cdf((cuts[k] - avg[:, k]) / np.sqrt(within_sd[k] ** 2 + (S["gap"][:, k] / 2) ** 2)) for k in range(4)], 0)
    zavg = zscore(np.mean([zscore(avg[:, k]) for k in range(4)], 0))
    comp = W_AVG * zavg - W_BE * zscore(be) - W_NW * zscore(S["nw"]) \
        - W_GAP_EACH * zscore(np.abs(S["gap"][:, 2])) - W_GAP_EACH * zscore(np.abs(S["gap"][:, 3]))
    return fraser_rating_from_z(zscore(comp))


sim = dict(abs_d_1v1=[], abs_d_1v5=[], rms_1v5=[], spearman_1v1=[], spearman_true=[], gap_rel=[], avg_rel=[],
           be_rel=[], top20_hit=[], pi50=[])
example_sd = None
for rep_i in range(N_SIM_REPS):
    S = draw_schools()
    ys = [one_year(S) for _ in range(5)]
    rt = true_rating(S)
    r = [pct_from_rank(tieranks(y["rating"]), NS) for y in ys]
    r5 = pct_from_rank(tieranks(np.mean([y["rating"] for y in ys], 0)), NS)
    pt = pct_from_rank(tieranks(rt), NS)
    sim["abs_d_1v1"].append(np.abs(r[0] - r[1]))
    sim["abs_d_1v5"].append(np.abs(r[4] - r5))
    sim["rms_1v5"].append(np.sqrt(np.mean((r[4] - r5) ** 2)))
    sim["spearman_1v1"].append(spearmanr(ys[0]["rating"], ys[1]["rating"])[0])
    sim["spearman_true"].append(spearmanr(ys[0]["rating"], rt)[0])
    sim["gap_rel"].append(np.nanmean([pd.Series(ys[0]["gap"][:, j]).corr(pd.Series(ys[1]["gap"][:, j])) for j in range(2)]))
    sim["avg_rel"].append(np.mean([np.corrcoef(ys[0]["avg"][:, k], ys[1]["avg"][:, k])[0, 1] for k in range(4)]))
    sim["be_rel"].append(np.corrcoef(ys[0]["be"], ys[1]["be"])[0, 1])
    # schools whose TRUE percentile is in the middle (45-55): spread of the observed percentile
    mid = (pt > 45) & (pt < 55)
    sim["pi50"].append(r[0][mid])
    t20 = pt >= 80
    sim["top20_hit"].append(np.mean(r[0][t20] >= 80))
    if example_sd is None:
        example_sd = dict(sd_avg=[float(np.std(ys[0]["avg"][:, k])) for k in range(4)],
                          sd_mean_of_4z=float(np.std(np.mean([zscore(ys[0]["avg"][:, k]) for k in range(4)], 0))),
                          sd_gap=[float(np.nanstd(ys[0]["gap"][:, j])) for j in range(2)],
                          mean_gap=[float(np.nanmean(ys[0]["gap"][:, j])) for j in range(2)],
                          sd_comp=float(np.std(ys[0]["comp"])))

d11 = np.concatenate(sim["abs_d_1v1"]); d15 = np.concatenate(sim["abs_d_1v5"]); p50 = np.concatenate(sim["pi50"])
R["simulation_noise_only"] = dict(
    reps=N_SIM_REPS, assumptions=dict(GENDER_EFFECT=GENDER_EFFECT, GAP_TAU=GAP_TAU),
    year_vs_year=dict(median_abs_dpct=float(np.median(d11)), p90=float(np.quantile(d11, .9)),
                      spearman=float(np.mean(sim["spearman_1v1"]))),
    year_vs_5yr_avg=dict(median_abs_dpct=float(np.median(d15)), mean_abs_dpct=float(d15.mean()),
                         p90=float(np.quantile(d15, .9)), rms=float(np.mean(sim["rms_1v5"])),
                         share_gt10=float((d15 > 10).mean()), share_gt20=float((d15 > 20).mean())),
    share_of_actual_variance_rank_vs_rank5_explained_by_sampling=float(np.mean(sim["rms_1v5"]) ** 2 /
                                                                      R["rank_vs_rank5"]["rms_dpct"] ** 2),
    spearman_observed_vs_true_rating=float(np.mean(sim["spearman_true"])),
    one_year_reliability=dict(avg_score=float(np.mean(sim["avg_rel"])), gender_gap=float(np.mean(sim["gap_rel"])),
                              below_expectations=float(np.mean(sim["be_rel"]))),
    true_median_school_observed_pct_90pct_interval=[float(np.quantile(p50, .05)), float(np.quantile(p50, .95))],
    true_top20pct_school_observed_in_top20pct=float(np.mean(sim["top20_hit"])),
    population_sds=example_sd)

# -------------------------------------------------------------- 6. gender-gap worked example (linearised)
# School: grade-7 literacy, 30 girls, 30 boys; girls average 20 points above boys. Effects of three
# hypothetical changes on the composite, holding the province-wide standardisation constants fixed.
sd_avg_g7lit = example_sd["sd_avg"][2]; sd_m4 = example_sd["sd_mean_of_4z"]; sd_gap = example_sd["sd_gap"][0]
sd_comp = example_sd["sd_comp"]
be_slope = norm.pdf((cuts[2] - mean_true[2]) / within_sd[2]) / within_sd[2] / 4   # d(be)/d(points), 1 of 4 tests
sd_be = float(np.std(one_year(draw_schools())["be"]))


def d_rating(d_avg_points, d_absgap_points, d_be=0.0):
    dz_avg = (d_avg_points / sd_avg_g7lit) / 4 / sd_m4
    dcomp = W_AVG * dz_avg - W_GAP_EACH * d_absgap_points / sd_gap - W_BE * d_be / sd_be
    return FR_SIGMA * dcomp / sd_comp


ex = {}
for label, d_avg, d_gap in [("A: boys +20 (gap 20->0)", +10, -20), ("B: girls -20 (gap 20->0)", -10, -20),
                            ("C: girls +20 (gap 20->40)", +10, +20), ("D: everyone +20 (gap unchanged)", +20, 0)]:
    dbe = -be_slope * d_avg     # below-expectations moves opposite to the mean (normal approx)
    ex[label] = dict(d_rating=round(float(d_rating(d_avg, d_gap, dbe)), 3),
                     d_rating_ignoring_be=round(float(d_rating(d_avg, d_gap)), 3))
R["gender_gap_worked_example"] = dict(scenarios=ex, inputs=dict(sd_avg_g7lit=sd_avg_g7lit, sd_mean4z=sd_m4,
                                      sd_abs_gap=sd_gap, sd_be=sd_be, sd_comp=sd_comp, be_slope_per_point=be_slope))
# sampling SE of a 30 v 30 gap vs the assumed true between-school SD
R["gender_gap_sampling"] = dict(se_gap_30v30=float(within_sd[2] * np.sqrt(2 / 30)), se_gap_15v15=float(within_sd[2] * np.sqrt(2 / 15)),
                                expected_abs_gap_if_true_gap_0_n30v30=float(within_sd[2] * np.sqrt(2 / 30) * np.sqrt(2 / np.pi)),
                                assumed_true_gap_sd=GAP_TAU)

# -------------------------------------------------------------- figures
try:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 4))
    bins = np.arange(0, 80, 2.5)
    ax.hist(both.dpct.abs(), bins=bins, density=True, alpha=.55, color="#3b6ea5", label="Actual |pct - pct5| (Fraser 2026)")
    ax.hist(d15, bins=bins, density=True, histtype="step", lw=2, color="#c0504d", label="Simulated: sampling noise only")
    ax.set_xlabel("|percentile this year - percentile of 5-yr rating| (points)"); ax.set_ylabel("density")
    ax.legend(frameon=False); ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); fig.savefig(FIG / "rank_noise.png", dpi=130)
except Exception as e:  # pragma: no cover
    print("figure skipped:", e)


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.floating, float)):
        return round(float(o), 4)
    if isinstance(o, np.integer):
        return int(o)
    return o


(OUT / "fraser_review.json").write_text(json.dumps(_clean(R), indent=1))
print(json.dumps(_clean(R), indent=1))
