# Methodological review: Fraser Institute *Report Card on British Columbia's Elementary Schools 2026*

Source: `data/raw/fraser/bc-elem-2026.pdf`, 28 pages. Page numbers below are the **printed** page numbers,
with the PDF page in brackets (printed page = PDF page − 2). Every number marked *(computed)* comes from
`research/fraser_review.py`, which writes `research/out/fraser_review.json`. Re-run it with
`python3 research/fraser_review.py`. The raw FSA data are the BC Data Catalogue school-level FSA extracts,
described in `better_score.md`.

## 0. What Fraser actually does (verified against the PDF)

| Step | What the PDF says | Where |
|---|---|---|
| Universe | 1,032 schools: 702 enrol grade 4 and grade 7 ("Type 1"), 330 have no grade 7 ("Type 2"). For Type 2 schools, grade-7 results are those of the students who did grade 4 there. | p.5 [7] |
| Inclusion | "at least 10 students in both grade 4 and grade 7"; ranks 2024/2025 | p.10 [12] |
| Indicators | (1–4) average FSA score for G4 literacy, G4 numeracy, G7 literacy, G7 numeracy; (5–6) the absolute boy/girl gap in G7 literacy and G7 numeracy; (7) % of tests at "emerging" (*Below expectations*); (8) % of tests not written | p.6 [8], p.7 [9] |
| Standardisation | Each indicator is z-scored over the all-schools distribution, separately for each year. The 4 averages are combined and re-standardised. | p.7 [9], p.20 [22] steps 1–3 |
| Weights | averages **45%**; gender gap **10% each** (20% in total); tests not written **10%**; below expectations **25%**. Single-sex schools: 45 / 20 / 35 (average / not written / below). | p.20 [22] step 4 |
| Rating | The composite is re-standardised and truncated at z = 2.2 (rating 10) and z = −3.29 (rating 0). Rating = μ + σ·z with μ = (0 − 10·Zmin/Zmax)/(1 − Zmin/Zmax) **= 5.993**, σ = (10 − μ)/Zmax **= 1.821** *(computed)*. Rounded to one decimal. | p.20–21 [22–23] steps 5–8 |
| Relative | "the Overall rating … is a relative rating … to show improvement … it must improve more than the average" | p.21 [23] |
| Trend | Shown only with 5 years of data and when "nine times out of 10" significant | p.8 [10] |
| SES | **No parental-income or other SES indicator.** A full-text search of the PDF finds no "income" or "socio-economic". The detailed per-school reports (ELL %, French immersion %, special needs %, p.8 [10]) are on the website, not in this PDF. The introduction says the results hold "even when we take into account factors such as the students' family background" (p.3 [5]), but this report shows no such adjustment. | p.3 [5], p.8 [10] |

The brief said "gender gaps 20%". That is right as a total: the PDF gives 10% to each of the two grade-7 gaps.

## 1. Construct validity: what the rating does and doesn't measure

* **FSA content.** FSA is a low-stakes, census-style test of literacy and numeracy, sat each **fall** (Oct–Nov) in grades 4
  and 7. It does not count toward marks. The open-data notes say the 2021/22 redesign (reading and writing merged into
  "Literacy", new vendor) makes it "a new dataset", not comparable with 2017–21 (FSA field definitions, BC Data Catalogue).
  Fraser's 5-year rank averages therefore span the 2021 break.
* **Timing.** A fall grade-4 test measures what was learned in K–3. A fall grade-7 test measures K–6. For Type 2 schools the
  grade-7 component is a middle school's result, credited to the elementary school (p.5 [7]). The rating is a cumulative
  attainment snapshot. It is not a school effect ("value added"): there is no prior-attainment baseline.
* **Not measured.** Science, the arts, writing beyond the literacy items, social and emotional outcomes, growth, and
  everything in grades 1, 2, 3, 5 and 6 as a separate measure.
* **The 8 indicators are mostly one thing.** In the 2024/25 open data, each of the four averages correlates with the
  Fraser rating at Spearman **0.84–0.88**, and % below expectations at **−0.93** *(computed)*. A replication that uses only
  open-data indicators and leaves out the gender gaps reaches **Spearman 0.953 (Pearson R² = 0.92, n = 1,012)** against the
  published rating. In practice the rating is "average FSA score plus a little non-participation and noise".

## 2. Weighting and standardisation

* **Fixed but arbitrary weights.** No justification is given beyond the description. Below expectations (25%) is largely a
  nonlinear transform of the averages: its one-year reliability is 0.96 in the simulation and it correlates −0.93 with the
  rating. So about 70% of the weight measures the same latent level twice, with a threshold effect.
* **The z-scores are relative, by construction.** Every indicator is standardised within each year over the schools in the
  report. The rating is therefore relative. The PDF says so (p.21 [23]): if every school improved by the same amount, every
  rating would stay the same. Ratings are not comparable across years as levels of achievement. "Rating went from 6.1 to 6.4"
  means "moved up relative to the others".
* **Truncation.** z ≥ 2.2 is capped at 10. Under normality about 14 of 1,032 schools would hit 10. **28 schools have
  10.0** *(computed)*. The upper tail is heavier than normal, mostly small independent schools. So rank 1 is a 28-way tie,
  and differences among the very top schools are erased.
* **Effective rating distribution.** Mean 5.98 and SD 1.77 across the 1,032 schools, close to the implied μ = 5.99 and
  σ = 1.82.

## 3. The gender-gap indicator (20%): rewarding the wrong thing

The indicator is |girls' mean − boys' mean| in G7 literacy and in G7 numeracy. Smaller is better, whatever the reason the gap
is small.

**(a) It is mostly noise.** With within-school student SDs of about 92 FSA points (open data), a school with 30 girls and 30
boys has a sampling standard error on its gap of **23.8 points**, and **33.7** with 15 and 15 *(computed)*. Even if the true
gap were zero, the expected |observed gap| would be **19 points**. True between-school differences in the gap are almost
certainly much smaller than that. (The open data have no gender breakdown, so the true spread is an **assumption** in the
simulation: SD 6 points.) In the simulation, the one-year reliability (year-1 vs year-2 correlation) of the gap indicator is
**0.11**. For the average scores it is 0.92. **20% of the weight goes to an indicator that is about 90% noise.**

**(b) It can be improved by making some students worse.** The worked example uses the standardisation constants from the
simulation: school-level SD of the G7 literacy average 54.3 points, SD of |gap| 22.6, SD of the composite 0.72. The school
has girls 20 points ahead of boys in G7 literacy, 50/50 split. Each scenario below is applied to that school, with the other
schools held fixed:

| Scenario (G7 literacy only) | G7 lit avg | gap | Δ rating *(computed)* |
|---|---|---|---|
| A. boys +20 | +10 | 20 → 0 | **+0.31** |
| B. **girls −20** (girls get worse) | −10 | 20 → 0 | **+0.14** |
| C. girls +20 (girls get better) | +10 | 20 → 40 | **−0.14** |
| D. everyone +20 | +20 | unchanged | +0.17 |

Making the girls 20 points *worse* raises the rating by **+0.14**, almost as much as making *every* student 20 points better
(+0.17). Making the girls better *lowers* it. In the middle of the table, 0.14 rating points is about **3 percentile points
(~30 places)** (§6). (The Δs include the effect on % below expectations through a normal approximation. Without that term:
+0.28, +0.17, −0.17, +0.11.)

**(c) Mechanical penalty for small cohorts.** E|gap| shrinks only as 1/√n, so small schools have larger expected gaps from
noise alone. That penalises small schools regardless of teaching.

## 4. Non-participation and selection

* **Scale.** In 2024/25, 15.8% of expected public-school grade-4 literacy tests were not written, against 8.9% in
  independent schools (province rows of the open data). Across schools, mean non-participation is **13.8% public vs 5.2%
  independent** (medians 8.7% vs 2.7%). The district medians are very uneven: **Maple Ridge–Pitt Meadows 69%, Vancouver
  44%, Burnaby 41%**, CSF 37% *(computed, 2021/22–2025/26 pooled, `better_score.json`)*. This looks like organised opt-out
  in some districts, not individual school behaviour.
* **How Fraser treats it.** "Tests not written" carries 10%, and the averages and % below expectations use writers only. A
  school with 70% opt-out is therefore (i) penalised on the 10% indicator, and (ii) measured on a self-selected 30% whose
  direction of bias is unknown. Non-writers in BC are plausibly weaker on average (exemptions, absences), but organised
  opt-outs could go either way. Not written correlates **−0.32** with the Fraser rating and **−0.17** with the mean grade-4
  score *(computed)*. Most of the penalty is the indicator itself, not lower scores.
* **What the open data show.** When we score Vancouver, Maple Ridge and Burnaby schools on writers only, they jump by up to
  ~50 percentile points relative to Fraser: Alexander Robinson (Maple Ridge, 81% not written), Florence Nightingale, David
  Lloyd George, Emily Carr (Vancouver, 63–71%). See `better_score.md`. Neither number is "right". The writer-only score is
  biased up if non-writers are weaker. Fraser's rating mixes a participation penalty into "academic performance".
* **Independent schools.** Mean Fraser rating **8.06 (independent, n = 157) vs 5.59 (public, n = 855)**. In the province rows, the independent
  grade-4 literacy mean is 522 against 449 public, a gap of ~0.7 student SD. Selective admission, fees (family SES) and
  higher participation all push the same way, and Fraser adjusts for none of them. Independent schools also choose whether
  to keep weaker students.
* **French immersion.** Public schools with early French immersion average **6.01** against **5.52** for other public schools
  (n = 133 vs 722) *(computed; EFI flag from BCGW)*. EFI is a self-selected programme: families opt in, and attrition out of
  EFI is disproportionately among struggling students. Dual-track schools mix both groups. Fraser reports the % in French
  immersion on the website but does not adjust for it.
* **Small schools.** Median grade-level cohort is about 26 writers in the bottom decile of the Fraser rating, about 45 in the
  middle deciles and 34 in the top decile *(computed)*. Small schools are over-represented at both extremes, which is the
  signature of noise. Mean |rating − 5-yr rating| falls from **0.53 (smallest quartile) to 0.39 (largest)**.

## 5. Small-n noise: how much of the rank movement is real?

**Observed (published table).** 767 schools have both a rank and a 5-year rank. Using the app's transform
pct = (1032 − rank)/1031:

| |pct − pct5| | median | mean | 90th pct | share >10 | share >20 | RMS |
|---|---|---|---|---|---|---|
| Fraser 2026 (actual) | **7.8** | 10.3 | 24.1 | 43% | 17% | 13.8 |
| Simulation, *pure student sampling* | 3.5 | 4.8 | 10.9 | 12% | 1.1% | 6.6 |

**Simulation design** (`fraser_review.py`). We rebuild Fraser's full procedure (all 8 indicators, weights, re-standardisations,
truncation, ties) for 1,032 synthetic schools, 20 replications. The true school means come from a 4-test covariance matrix
estimated from the 2024/25 open data, minus the sampling variance. True between-school SD is 52–64 points and the correlation
between G4 and G7 true means is 0.79–0.83. Within-school SD is ~91. Cohort sizes and non-participation rates are resampled
from the real Fraser schools (median 37 grade-4 and 39 grade-7 writers). Cut scores for "emerging" are inferred from the
province proficiency shares. Gender effects are **assumptions** (girls +12 in literacy, −3 in numeracy, school SD of the true
gap 6). Each "year" re-draws only the students. The truth is identical across years.

Results:
* **Pure student sampling explains ≈ 23% of the variance of (pct − pct5)** in the published table.
* A school that is truly at the **50th percentile** shows up anywhere between the **29th and 69th** percentile (90% range)
  in a single year.
* A school truly in the **top 20%** is shown in the top 20% only **82%** of the time.
* The single-year Fraser rating correlates **0.946** with the true rating, and one year correlates **0.937** with the next.

**The remaining ~77% is mostly cohort-to-cohort variation, not lasting change.** In the open data, the year-to-year rank
correlation of a Fraser-like composite (no gender gap) is **0.82, 0.80, 0.78, 0.74 at lags 1–4**. That slow decay means
most of the year-to-year movement is transient. Extrapolating to lag 0 gives a transient share of **≈15%** of single-year
variance. If *all* movement were transient, var(rating − 5-yr rating)/var(rating) would be 0.8 × 0.153 = **0.1225**. The
published table shows **0.122**. **The published rank-vs-5-yr-rank movement is fully consistent with being transient**:
sampling, plus a different cohort of children, plus test-day effects. For a parent, transient variation is noise, because
their child will be in a different cohort. Only a small drift (correlation falling ~0.025 per year) points to lasting change.

**Trend flag.** The "nine times out of 10" significance level (p.8 [10]) applied to 767 schools should give roughly 10% ≈
77 false trend flags even with no real change. The table shows **109 trends (72 up, 37 down)**. Most flagged trends are
expected to be false positives.

Figure: `research/fig/rank_noise.png` (actual vs simulated |pct − pct5|).

## 6. Ties, rounding and the rank → percentile transform

* Ratings take **89 distinct values** across 1,032 schools. **1,021 schools share their rank with at least one other
  school.** The median tie group is 19 schools, and the largest is **31 schools at 5.4**.
* Ranks are competition ranks (1, 1, …, 1, 29). A 0.1 difference in rating is worth very different amounts of percentile:

| Rating band | schools per 0.1 | percentile points per 0.1 |
|---|---|---|
| < 4 | 4.2 | 0.4 |
| 4–5 | 14.7 | 1.4 |
| 5–6 | 23.5 | **2.3** |
| 6–7 | 25.1 | **2.4** |
| 7–8 | 14.3 | 1.4 |
| 8–9 | 6.3 | 0.6 |
| 9–10 | 7.3 | 0.7 |

In the middle of the table, 0.1 rating points (≈ 0.055 SD of the composite, far inside its noise) moves a school
**~24 places / 2.4 percentile points**. "Rank 400 vs rank 500" is about 0.4 rating points, which is less than the
single-year noise. The percentile used by the app (`schools.json`, pct = (N − rank)/(N − 1)) inherits the ties: all 28
schools rated 10 get pct = 100, and a tie group's members all get the best rank's percentile.

## 7. Socio-economic confounding

* The 2026 report has **no SES adjustment and no parental-income column** (§0). (The brief says Fraser publishes parental income
  only in some reports. We did not check earlier editions. This one has none.)
* We assigned each school the **2023 BC Socio-economic Index (BC Stats, CHSA level)** of the Community Health Service Area
  that contains it (point in polygon; data from the BC Data Catalogue and BCGW, see README). Fraser rating vs SEI:
  **public Spearman 0.51 (R² = 0.26, n = 855); independent 0.57 (n = 157)**. A CHSA has ~20k residents, so this is a coarse
  neighbourhood proxy. Catchment-level census income (dissemination areas) would almost certainly show a stronger
  relationship. Statistics Canada's sites were not reachable from this sandbox.
* Consequence: the rating mixes school effectiveness with intake. A high rating in an affluent catchment tells you mostly
  what kind of families live there. That may well be what a home buyer wants to know, but it is not evidence that the school
  "adds" more.

## 8. Verdict

| Aspect | Assessment |
|---|---|
| Arithmetic | Transparent and reproducible (we reproduce it to Spearman 0.95 without the gap indicators) |
| Main signal | Average FSA attainment, which is real and fairly stable (adjacent-year school-mean Spearman 0.70–0.81) |
| Gender gap (20%) | ~90% noise; perverse incentive (worked example); should be dropped |
| Non-participation | Conflates district opt-out policy with school quality; writer-only scores are biased in an unknown direction |
| Precision | Middle-of-table ranks are ±20 percentile points; ties are huge; "trends" are mostly chance |
| Causality | None: no SES or prior-attainment adjustment; independent and EFI schools are selected |

**Use instead:** a multi-year, shrunken, uncertainty-aware attainment estimate (`better_score.md`), shown with its interval
and with the non-participation rate beside it, never as a single rank.
