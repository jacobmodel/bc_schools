# Research: how good is the Fraser ranking, what's better, and what would it mean in PISA terms?

Everything here is reproducible from `/home/user/bc-catchments`:

```bash
python3 research/fraser_review.py   # Task 1 numbers  -> research/out/fraser_review.json, fig/rank_noise.png  (~15 s)
python3 research/better_score.py    # Task 2          -> research/school_scores.csv, out/better_score.json, fig/eb_vs_fraser.png
python3 research/pisa_linking.py    # Task 3          -> research/pisa_equivalents.csv, out/pisa_linking.json
```

Needs Python 3.13 with pandas, numpy, scipy, shapely, rapidfuzz and matplotlib. All tunable assumptions are in a
`PARAMETERS` block at the top of each script.

| File | What |
|---|---|
| `methodology_review.md` | Task 1: critique of Fraser's method, with page references and computed numbers |
| `better_score.md` | Task 2: data inventory, empirical-Bayes model, results, North Shore example |
| `pisa_linking.md` | Task 3: FSA → PISA-equivalent linking, sources, caveats, North Shore example |
| `school_scores.csv` | 1,349 schools: EB literacy, numeracy and overall scores with 90% CIs, % on track, rank and 90% rank interval, P(top 20%), non-participation, SES-adjusted score, Fraser columns; keyed by name + city + BCGW id + MINCODE |
| `pisa_equivalents.csv` | Linked PISA-equivalent math and reading with 90% intervals, plus method-sensitivity columns |
| `common.py` | Loaders, masking-aware count deduction, FSA ↔ BCGW name matching, Fraser rating formula, CHSA SES lookup |
| `raw/` | Downloads, one folder each, treated as untrusted data (parsed only) |
| `out/` | Machine-readable results (JSON) and `fraser_replication.csv` |

## Headline findings

**Fraser (Task 1)**

* Weights confirmed from the PDF (p.20): averages 45%, below expectations 25%, **gender gaps 10% + 10%**, not written 10%.
  The rating is a re-standardised z truncated at [−3.29, 2.2], mapped to 5.99 + 1.82·z. It is **relative**, and the PDF
  says so (p.21).
* The rating is essentially average FSA attainment. Our open-data replication *without* the gender gaps matches it at
  **Spearman 0.95 (R² 0.92)**.
* **The gender-gap indicator is ~90% noise** (simulated one-year reliability 0.11; sampling SE of a 30 v 30 gap ≈ 24 points).
  It is also perverse: lowering girls' scores by 20 points in a girls-ahead school *raises* the rating by ≈ +0.14, almost as
  much as raising everyone by 20 (+0.17).
* **Noise.** Pure student sampling explains ≈ 23% of the published |rank − 5-yr rank| variance. Adding cohort-to-cohort
  variation, the observed movement is *entirely* consistent with transient variation (predicted variance ratio 0.1225 vs
  observed 0.1222). A truly median school appears anywhere from the 29th to the 69th percentile in a single year. In the
  middle of the table a 0.1 rating step = ~24 places. Expect 1,021/1,032 schools to share a rank. 109 "trends" against
  ~77 expected by chance at Fraser's 90% threshold.
* **Selection and confounding.** Not-written averages 13.8% in public vs 5.2% in independent schools (district medians up
  to 69% in Maple Ridge and 44% in Vancouver). Independent mean rating 8.06 vs public 5.59. EFI public 6.01 vs 5.52. No SES
  adjustment and no parental income in the 2026 report. The Fraser rating vs the CHSA socio-economic index: Spearman 0.51
  (public).

**Better score (Task 2)**

* **School-level FSA open data exist** on the BC Data Catalogue: 2007/08–2025/26, with means, SDs and proficiency counts.
  Masking includes complementary suppression, so means are the robust quantity.
* Empirical-Bayes model over 2021/22–2025/26: between-school SD τ ≈ 0.42–0.48 student SD, cohort shock ω ≈ 0.24–0.25 SD
  (bigger than one-year sampling error). Median posterior SD 0.11.
* Correlation with Fraser: Spearman **0.90** with the 1-year rating and **0.94** with Fraser's 5-year rating.
* Ranks are uncertain: median 90% rank interval ≈ **377 places** of 1,349. 171 schools are near-certain top-20% and 225
  are genuinely uncertain.
* The biggest disagreements with Fraser are opt-out schools (Vancouver, Maple Ridge, Burnaby: +40–50 percentile points on a
  writers-only basis, flagged) and small or Type-2 schools.
* North Shore: Westcot +1.18 SD (rank 14, CI 9–28), Highlands +0.52 (123, 87–200), Norgate −0.32 (1,041, 777–1,178).

**PISA (Task 3)**

* Only a distributional, assumption-laden link is possible. **The key is using the school-mean spread**: τ ≈ 0.43 student SD
  in BC, ICC ≈ 0.15–0.19, not the student spread.
* Westcot ≈ **580 math (560–602)**, about Singapore's national mean (575). Highlands ≈ **532 (519–548)**, about Japan's
  mean (536). Norgate ≈ **474 (457–489)**, about the OECD average (472). BC = 496.
* BC/Canada/OECD/Singapore/Japan/Estonia means come from web-search quotes of OECD and CMEC documents (direct fetch
  blocked). BC SDs and the PISA ICC are **placeholders**.

## Solid vs speculative

| Solid | Reasonable but assumption-dependent | Speculative |
|---|---|---|
| Fraser's formula and weights; the replication; rank ties and compression; the non-participation pattern; school-mean reliability and cohort variance from open data; the EB ordering of schools | Simulation size of the gender-gap noise (the true gap spread is assumed); share of movement that is "transient"; % on track (partly imputed through masking); SES adjustment (CHSA is coarse) | Every PISA-equivalent number: BC SD, ICC and persistence ρ are placeholders or assumptions; FSA→PISA construct equivalence is untested |

## What we could and couldn't access

* ✅ catalogue.data.gov.bc.ca (CKAN API and downloads): FSA 2017–2026 school-level CSVs and docs; BC Socio-economic Index 2023.
* ✅ openmaps.gov.bc.ca (BCGW WFS): CHSA boundaries.
* ❌ studentsuccess.gov.bc.ca: refused by the sandbox proxy. Not needed now; nothing was attempted to work around it.
* ❌ www12/www150.statcan.gc.ca (census DA income), cmec.ca, www2.gov.bc.ca, oecd.org: refused or unresolvable. PISA
  figures came via web search instead and are marked as such.

## Data that would improve this

1. **Catchment-level SES**: census 2021 DA median household income, area-weighted into `data/build/catchments`. This would
   be a much better adjustment than CHSA.
2. **BC PISA 2022 tables** (CMEC *Measuring Up*: provincial SDs and percentiles) and the **OECD between-school variance
   for Canada**, to replace the placeholders.
3. **Student-level or gender-split FSA** (Ministry, by request): would allow exact replication of Fraser and proper
   handling of non-writers.
4. School-level **ELL / Indigenous / special-needs shares**: the Student Headcount by Grade dataset in the catalogue has
   Indigenous counts per school. These are candidate covariates, but adjusting for them is a value judgement.
