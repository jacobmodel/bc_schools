# A better school score from raw BC FSA data

Code: `research/better_score.py` (parameters at the top). Output: `research/school_scores.csv` (1,349 schools) and
`research/out/better_score.json`. Figure: `research/fig/eb_vs_fraser.png`.
Run: `python3 research/better_score.py` from `/home/user/bc-catchments`. It takes about 10 s.

## 1. What raw data exists, and what we could reach

| Source | Status | What it has |
|---|---|---|
| **BC Data Catalogue, "BC Schools – Foundation Skills Assessment (FSA)"** (CKAN `package_search?q=foundation skills assessment` → `bc-schools-foundation-skills-assessment-fsa-`) | **Downloaded** → `research/raw/fsa_2021_26_csv/` (2021/22–2025/26), `research/raw/fsa_2017_21_csv/` (2017/18–2020/21), plus definitions, "working with", extended description and FAQ PDFs in their own folders | One row per school × year × grade (4, 7) × skill (Literacy, Numeracy): expected writers, writers, non-writers, # emerging / on track / extending, **mean, median and SD of the IRT scale score**. School level is "All Students" only (no gender, no Indigenous split). Licence: Open Government Licence – BC. |
| BC Data Catalogue, "B.C. Socio-economic Index" (BC Stats, 2023, CHSA level) | **Downloaded** → `research/raw/sei_chsa_2023/` | Composite SES index 0–100 plus economic, education, health and community sub-indices for 230 Community Health Service Areas |
| BCGW WFS `WHSE_ADMIN_BOUNDARIES.BCHA_CMNTY_HEALTH_SERV_AREA_SP` (openmaps.gov.bc.ca) | **Downloaded** → `research/raw/chsa_boundaries/` | CHSA polygons, used to place schools in a CHSA |
| studentsuccess.gov.bc.ca (per-school reports) | **Not reachable** (sandbox proxy refuses the host). Not attempted any other way, per instructions. | Same FSA numbers presented per school; not needed now that the catalogue extract exists |
| Statistics Canada census (dissemination-area income) | **Not reachable** (www12/www150.statcan.gc.ca refused) | Would allow catchment-level SES (see §6) |

**Masking caveat (important).** The definitions say "Msk" means "numbers fewer than 10". The file also applies
*complementary* suppression. Example: Westcot G4 numeracy 2021/22 has 51 writers and 24 extending, with both emerging and
on-track masked. They cannot both be < 10. `common._deduce_counts` therefore treats a masked count as [0, row total] and
uses the accounting identities to fill what it can. School **mean scores are masked only when the whole row is** (fewer
than 10 expected writers, 17.7% of rows). The *mean scale score* is therefore the robust quantity, and proficiency counts
are partly imputed. The column `share_emerging_imputed` says how much.

The 2021/22 FSA redesign makes 2017–21 not comparable ("new dataset" per the definitions PDF), and 2020/21 was a COVID
February sitting. The model uses **2021/22–2025/26 only**. The 2017–21 file is downloaded for reference.

Note on timing: the catalogue already has **2025/26** FSA results, which are newer than the 2024/25 data in Fraser's 2026
report.

## 2. Model

For school *s*, domain D ∈ {Literacy, Numeracy}, and observation *j* (grade × year):

```
d_j   = (school mean_j − province mean_j) / province student SD_j          # BC-student-SD units, per test-year
d_j   = θ_sD + η_j + e_j
e_j   ~ N(0, (school SD_j / province SD_j)² / n_j)                          # student sampling
η_j   ~ N(0, ω²)                                                            # cohort / year / grade shock
θ_sD  ~ N(m0, τ²)                                                           # between-school spread
```

* ω² and τ² are estimated by the method of moments: ω² from within-school dispersion beyond sampling, τ² from between-school
  dispersion of well-measured schools.
* Observations are precision-weighted, with **recency weight 0.5^(age / HALFLIFE)** (default half-life 4 years).
* The posterior mean is shrunk toward m0 (the BC mean by default, or the sector mean with `PRIOR_GROUP="sector"`).
* **Overall** = mean of the Literacy and Numeracy posteriors. Its SD assumes the two domains' errors correlate 0.6 (same
  children).
* **Proficiency** (% on track or extending) uses the same machinery on the logit scale, with masked emerging counts imputed
  from a normal approximation to the school's score distribution against the province's "emerging" cut. The cut is inferred
  from province shares: G4 Lit ≈ 415, G4 Num ≈ 428, G7 Lit ≈ 399, G7 Num ≈ 434 IRT points in 2024/25.
* **Rank uncertainty**: 4,000 joint draws from the school posteriors → 90% rank interval and **P(top 20%)**.
* **Non-participation** is reported (`nonpart_rate`), not scored. A sensitivity column `overall_if_nonwriters_lower` assumes
  non-writers would score `NONWRITER_SHIFT_SD = −0.5` SD below writers. **This is an assumption.**
* `flags`: `high_nonparticipation` (> 40% of expected tests not written; 214 schools) and `small_n` (< 100 writer-tests).
  Distributed-learning and online schools are excluded.

Estimated variance components (student-SD units):

| | τ (between-school SD of true level) | ω (cohort/year shock SD) | median shrinkage B |
|---|---|---|---|
| Literacy | **0.42** | 0.24 | 0.08 |
| Numeracy | **0.48** | 0.25 | 0.07 |

A school with 30 writers per grade per year has a sampling SE of about 0.17 SD in one year. The cohort shock (0.24) is
*larger* than the sampling error. This is the quantitative reason one-year ranks bounce (see `methodology_review.md` §5).
Pooling ~10 grade-year observations brings a school's posterior SD down to a median of **0.11 SD** for the overall score.

## 3. Results

**Agreement with Fraser** (1,020 matched schools):

* Spearman(EB overall, Fraser 2024/25 rating) = **0.897**. Excluding schools with > 40% non-participation: **0.917**.
* Spearman(EB overall, Fraser 5-year rating) = **0.941**. The EB score is closer to Fraser's own multi-year average than to
  its headline single-year rating, as expected from a pooled estimate.
* Literacy vs numeracy school scores: Spearman 0.93. Mean score vs % on track: 0.97.

**Uncertainty:**

* The median 90% rank interval spans **377 places** out of 1,349.
* **171** schools have P(top 20%) > 0.9. **225** have P(top 20%) between 0.1 and 0.9, which means we cannot say whether
  they are top-20%.

**Who moves** (percentiles recomputed within the 1,020 matched schools; median |move| 6.8 points, 90th percentile 21.7):

*Up, mostly opt-out districts* (writer-only data; Fraser penalises non-participation and possibly lower-scoring non-writers):

| School | City | Not written | Fraser pct | EB pct |
|---|---|---|---|---|
| Alexander Robinson | Maple Ridge | 81% | 6 | 58 |
| Florence Nightingale | Vancouver | 71% | 26 | 72 |
| David Lloyd George | Vancouver | 63% | 28 | 73 |
| Emily Carr | Vancouver | 65% | 48 | 89 |

*Up, with ordinary participation:*

| School | City | Fraser 1-yr | Fraser pct | EB pct | Likely reason |
|---|---|---|---|---|---|
| C.M. Finch | Fort St John | 4.5 | 19 | 64 | Type-2 school (G4 only). Fraser adds G7 results from the middle school. 5-yr Fraser rating 6.2 |
| Ray Shepherd | Surrey | 5.0 | 28 | 69 | 33% not written; strong G7 |
| Falkland | Falkland | 4.8 | 24 | 64 | small school; one bad Fraser year |
| des Deux-Rives (CSF) | Mission | 3.4 | 6 | 47 | francophone school; small; 31% not written |
| École Jules Quesnel | Vancouver | 5.9 | 48 | 87 | French immersion; 20% not written |

*Down:*

| School | City | Fraser 1-yr | Fraser pct | EB pct | Likely reason |
|---|---|---|---|---|---|
| Grindrod | Grindrod | 6.5 | 63 | 20 | tiny cohorts (~13–19 writers); 2024/25 was its best year; 2025/26 (not in Fraser) weak again |
| Walnut Park | Smithers | 6.1 | 53 | 13 | 2025/26 results (newer than Fraser's data; heavily weighted by the 4-yr half-life) are very weak (G7 num 321) |
| Errington | Errington | 7.3 | 80 | 44 | strong G4 but weak G7 in 2024/25; G7 average below BC average |
| Glenmerry | Trail | 6.4 | 61 | 25 | 2024/25 was its best year of five; Fraser's own 5-yr rating is 5.1 |
| Harwood | Vernon | 6.5 | 63 | 28 | same pattern; Fraser 5-yr rating 5.6 |

**Pattern:** Fraser's movers are a mix of (i) single-year noise, (ii) the participation penalty, (iii) the gender-gap
lottery and (iv) Type-2 attribution. Our score also includes (v) a newer year (2025/26). The EB score removes (i) and (iii) and reports (ii) separately. Set `YEARS=[2022,...,2025]` to compare like with like.

## 4. North Shore worked example

Units: BC student SD relative to the average BC writer. "Student pctile" = Φ(score), the percentile of the BC *student*
distribution at which the school's average student sits. "90% CI" for the score, "rank 90%" out of 1,349.

| School | n tests | not written | Overall (90% CI) | Student pctile | Rank (90%) | P(top 20%) | % on track Lit / Num | Fraser 1-yr / 5-yr |
|---|---|---|---|---|---|---|---|---|
| Westcot (WV) | 1,084 | 7% | **+1.18** (1.04–1.32) | 88 | 14 (9–28) | 1.00 | 95 / 96 | 10.0 / 9.9 |
| Cedardale (WV) | 742 | 0% | +0.95 (0.80–1.09) | 83 | 35 (23–58) | 1.00 | 94 / 94 | 9.7 / 9.7 |
| Highlands (NV) | 1,059 | 4% | **+0.52** (0.38–0.66) | 70 | 123 (87–200) | 1.00 | 88 / 87 | 8.4 / 8.1 |
| Montroyal (NV) | 651 | 6% | +0.32 (0.17–0.47) | 62 | 223 (153–378) | 0.65 | 83 / 78 | 7.2 / 6.9 |
| Lynn Valley (NV) | 884 | 6% | +0.16 (0.02–0.31) | 57 | 355 (244–564) | 0.09 | 80 / 72 | 6.1 / 6.8 |
| Ridgeway (NV) | 1,517 | 7% | +0.03 (−0.12–0.17) | 51 | 532 (375–734) | 0.00 | 74 / 68 | **7.5** / 6.7 |
| Larson (NV) | 1,137 | 9% | −0.09 (−0.23–0.06) | 47 | 699 (500–892) | 0.00 | 72 / 62 | 5.9 / 5.9 |
| Queen Mary (NV) | 998 | 10% | −0.33 (−0.48 – −0.18) | 37 | 1046 (825–1156) | 0.00 | 65 / 50 | 4.0 / 5.0 |
| Norgate (NV) | 292 | 27% | **−0.32** (−0.50 – −0.15) | 37 | 1041 (777–1178) | 0.00 | 63 / 53 | 3.8 / n/a |

Reading it:

* **Westcot vs Highlands.** On Fraser this is 10.0 vs 8.4, roughly "rank 1 vs rank 91". On the EB scale it is a 0.66-SD
  difference. Westcot's average student sits at the BC 88th percentile and Highlands' at the 70th. Both are near-certainly
  top-20% schools. The *ordering* is robust (the intervals don't overlap). The size of the gap is smaller than "1 vs 91"
  suggests.
* **Ridgeway.** Fraser's 2024/25 rating of 7.5 (84th percentile) looks like a good single year. Its 5-year Fraser rating is
  6.7, and the pooled EB places it at the BC median (rank interval 375–734).
* **Norgate.** Only ~290 writer-tests over 5 years, and 27% not written. With non-writers assumed −0.5 SD the score would be
  −0.46 instead of −0.32. Its CHSA (North Vancouver DM-West, SEI 63.9) is too coarse to describe Norgate's catchment, so
  its SES-adjusted value (−0.60) should not be trusted (§6).

## 5. Parameters to fiddle with (top of `better_score.py`)

| Parameter | Default | Effect |
|---|---|---|
| `HALFLIFE_YEARS` | 4 | `None` = equal weighting of 5 years; 1–2 = "what is the school like now" |
| `PRIOR_GROUP` | `"none"` | `"sector"` shrinks independents toward the independent mean (+0.7 SD) |
| `PRIOR_STRENGTH` | 1.0 | > 1 = more shrinkage of small schools |
| `OMEGA2_OVERRIDE` | None | Set the cohort variance by hand (e.g. 0 to see how much narrower intervals would be without cohort shocks) |
| `NONWRITER_SHIFT_SD` | −0.5 | Sensitivity column only |
| `CORR_LIT_NUM_ERR` | 0.6 | Width of the overall interval |
| `TOP_SHARE` | 0.20 | P(top X%) |
| `SES_ADJUST` | True | Adds `overall_ses_adj` |

## 6. SES adjustment: what we did and why it is only indicative

* Covariate: **2023 B.C. Socio-economic Index** of the CHSA containing the school (BC Stats via BC Data Catalogue; CHSA
  polygons from BCGW). It is public, recent and reproducible.
* Weighted regression over public schools only (independent intake isn't local): overall = −1.60 + 0.029·SEI. That is
  **+0.29 SD of school score per 10 SEI points** (public-school SEI SD = 6.9), **R² = 0.35**, n = 1,077.
* `overall_ses_adj` = residual. Spearman with the Fraser rating among public schools = 0.67, against 0.90 unadjusted.
* **Caveats.** (1) A CHSA has ~20k people and often spans rich and poor catchments. All West Vancouver schools share 2 SEI
  values, and Norgate shares DNV-West's value. Measurement error in the covariate under-adjusts. (2) Adjusting for SES
  answers "is the school doing better than schools with similar neighbourhoods?". That is a value-added-flavoured question,
  not "will my child be among high achievers". (3) A better covariate is the population-weighted census DA median income
  inside each catchment polygon (`data/build/catchments`). The hook is `common.sei_for_points`; swap in a DA-income lookup
  once StatCan is reachable.

## 7. How to plug in more data later

* **New FSA year:** re-download the catalogue CSV into `research/raw/fsa_2021_26_csv/` and add the year to `YEARS`.
* **Student Success per-school data:** same fields. Write it into the same long format (YEAR, TEST, N_W, AVG_SCORE,
  STDEV_SCORE, counts) and `eb()` works unchanged.
* **Gender-split school data** (Fraser has it from the Ministry; the open data do not) would only matter if you wanted to
  replicate Fraser exactly. We deliberately do not score gaps.
