# From FSA to an approximate "PISA-equivalent": an illustrative linking

Code: `research/pisa_linking.py` (all assumptions at the top). Needs `research/school_scores.csv` from
`better_score.py`. Output: `research/pisa_equivalents.csv` (1,349 schools) and `research/out/pisa_linking.json`.

> **Read this first.** No BC elementary student has a PISA score. What follows answers one question: *if a school's
> relative standing among BC students carried over to age 15, roughly where would that sit on BC's PISA scale, and
> how does that compare with other systems' averages?* It is a translation with several unverifiable assumptions. It is
> **not a measurement**, and the intervals below cover only the uncertainty we can parametrise.

## 1. Why there is no direct link

| | FSA | PISA |
|---|---|---|
| Who | census of grades 4 and 7 (fall), all BC public and funded independent schools | sample of **15-year-olds** (mostly grade 10) in a sample of BC secondary schools |
| Construct | curriculum-aligned literacy and numeracy | "literacy" for life: applied reading, maths, science (2022 focus: maths) |
| Stakes | low; 15–30% opt-out in many districts | low; school and student non-response. CMEC flags BC among provinces needing caution on non-response bias (via search: CMEC 2022 highlights) |
| Scale | IRT, 200–800, not linked to PISA | IRT, OECD mean ≈ 500 at origin, SD ≈ 100 at origin |
| Unit | the *elementary* school | the *secondary* school, which receives several elementary catchments |

There are no common items, no common students and no common population. So only a **distributional** linking is possible:
put the school at its position in a BC distribution, then read off the same position in BC's PISA distribution. That
assumes (a) the FSA and PISA rank BC students similarly, and (b) a school's relative standing persists 3–8 years into
secondary school.

## 2. Reference figures (PISA 2022)

Direct downloads from **cmec.ca, www2.gov.bc.ca and oecd.org were blocked** in this sandbox (proxy / DNS refusal).
The figures below were read from web-search results that quote the cited documents. Treat them as "via search" and verify
against the PDFs before publishing.

| System | Math | Reading | Science | Source |
|---|---|---|---|---|
| British Columbia | 496 | 511 | 519 | math: CMEC *Measuring Up 2022* <https://www.cmec.ca/Publications/Lists/Publications/Attachments/438/PISA-2022_Canadian_Report_EN.pdf>; reading and science: Taylor & Francis (2026) <https://www.tandfonline.com/doi/full/10.1080/0969594X.2026.2687498> (also BC summary <https://www2.gov.bc.ca/assets/gov/education/administration/kindergarten-to-grade-12/assessment/pisa_2022_bc_sum.pdf>, not fetched) |
| Canada | 497 | 507 | 515 | OECD PISA 2022 Results Vol. I <https://www.oecd.org/en/publications/2023/12/pisa-2022-results-volume-i_76772a36/full-report/how-did-countries-perform-in-pisa_dc514907.html> |
| OECD average | 472 | 476 | 485 | same |
| Singapore | 575 | 543 | 561 | same |
| Japan | 536 | 516 | 547 | same |
| Estonia | 510 | 511 | 526 | same |

**Not obtained, so these are placeholders (clearly marked in the code):**

* **BC student SD.** Placeholder **90 (math), 100 (reading)**, ± 8. The OECD-average within-country math SD is reported as
  ~90 (OECD *PISA 2022 Insights and Interpretations*, via search,
  <https://www.oecd.org/content/dam/oecd/en/publications/support-materials/2023/12/pisa-2022-results-volume-i_76772a36/PISA%202022%20Insights%20and%20Interpretations.pdf>).
  The reading value is an assumption.
* **Comparator SDs.** Placeholder 90 for every country, used only for the "percentile in country X" illustration.
* **PISA between-school share for BC/Canada (ICC).** Placeholder **0.12**, Monte-Carlo range 0.08–0.20. A secondary
  source (via search) says ~90% of Canada's variance is within schools, which gives ≈ 0.10. The OECD average is reported as
  ~0.3. **Unverified.** Table I.B1.x / II.x in the OECD PISA 2022 annex would settle it.

## 3. School-mean vs student distributions (this matters a lot)

A school *mean* varies much less than individual students do. From the FSA open data (our EB model), the persistent
between-school SD is **τ = 0.42 SD (literacy) and 0.48 SD (numeracy)** of the student distribution. The school-level ICC is
therefore τ²/(1+τ²) = **0.15 (literacy) and 0.19 (numeracy)**. That is within the plausible PISA range above, so the two
linkings below give similar answers.

Two linkings are implemented (`LINK_METHOD`):

1. **`student_z` (default).** The school's posterior mean θ is already in *BC student SD units*.
   PISA-eq = μ_BC + ρ · θ · σ_BC.
2. **`school_equipercentile`.** Take the school's z among BC school means (θ/τ) and place it on a BC PISA school-mean
   distribution with SD σ_BC·√ICC_PISA: PISA-eq = μ_BC + ρ · (θ/√ICC_FSA) · σ_BC · √ICC_PISA.

The two coincide when ICC_PISA = ICC_FSA. **The mistake to avoid** is mapping a school's *percentile among schools* onto
the *student* distribution. That would put the 99th-percentile school at μ + 2.3σ ≈ 705 in math, which is absurd. The
correct answer is about μ + 2.3·0.43·σ ≈ 585.

**Persistence ρ.** Empirical anchor: the *same cohort's* school mean in G4 (year t) vs G7 (year t+3) correlates **0.77
(math) and 0.75 (reading)** across ~1,390 schools. Disattenuated for single-year reliability (0.90), that is **0.85 / 0.83**.
That is an upper bound for FSA → age 15: same test family, students reshuffled into secondary schools, and a different
construct. The Monte-Carlo multiplies it by U(0.75, 1) (assumption), so the effective ρ is about 0.65–0.85.

**Uncertainty propagated** (4,000 draws per school): the school posterior (θ ± SD), the BC mean (± 4, placeholder), the BC SD
(± 8, placeholder), ρ discount (0.75–1) and, for method 2, ICC_PISA (0.08–0.20). Median 90% interval width is **±16–17
points** (33–34 points wide). That is the *parametric* part only. Structural doubt (does the FSA rank kids like PISA would?)
is not in it.

## 4. Results

Distribution of the linked school means (all 1,349 scored schools, math): p10 **458**, median **491**, p90 **531**, max
639 (a small independent school). **1.4%** of schools sit at or above Singapore's *national mean* (575), **8.3%** at or
above Japan's (536), and **22%** below the OECD average (472).

**"A school whose students resemble BC's top X%"** (student-level, BC SD placeholders; comparator SD 90 placeholder):

| BC student percentile | PISA math | ≈ percentile in OECD avg / Singapore / Japan / Estonia | PISA reading | ≈ percentile in OECD / SGP / JPN / EST |
|---|---|---|---|---|
| 50th | 496 | 61 / 19 / 33 / 44 | 511 | 65 / 36 / 48 / 50 |
| 75th | 557 | 83 / 42 / 59 / 70 | 578 | 87 / 65 / 76 / 77 |
| 90th | 611 | 94 / 66 / 80 / 87 | 639 | 97 / 86 / 91 / 92 |
| 95th | 644 | 97 / 78 / 89 / 93 | 675 | 99 / 93 / 96 / 97 |

## 5. Worked example: North Shore

The θ values are the EB posteriors from `school_scores.csv`. The "headline" is the Monte-Carlo median (with the ρ discount).

**Westcot (West Vancouver).** Numeracy θ = +1.26 SD (90% CI 1.11–1.42). The school's average student is at the **BC 90th
percentile** in numeracy (86th in literacy).
* Point arithmetic without discount: 496 + 0.852 × 1.263 × 90 = **593**.
* With the ρ discount (median ≈ 0.87 × 0.852): **580** math, **90% interval 560–602**. The school-equipercentile method
  gives 559–596 across ICC 0.08–0.20. Reading: **590 (572–612)**.
* Translation: *Westcot's students look like a group whose average would sit at roughly Singapore's national mean in
  maths (575)*. That is a selected, advantaged group compared with a whole country. Compare like with like: a BC student
  at the 90th percentile (611) would be at roughly Singapore's 66th percentile (placeholder SD).

**Highlands (North Vancouver).** θ_num = +0.55 (0.39–0.71), BC student percentile ~71 (math), ~69 (reading).
* **532 math (519–548)**, school-equipercentile 523–539. **546 reading (533–562)**.
* Around Japan's national mean in math (536), above Estonia (510).

**Norgate (North Vancouver).** θ_num = −0.33 (−0.53 to −0.13), BC student percentile ~37. Small (≈ 290 writer-tests over
5 years), 27% of tests not written.
* **474 math (457–489)**: ≈ OECD average (472), below BC (496). **488 reading (471–504)**.
* If non-writers are weaker (`overall_if_nonwriters_lower` = −0.46 SD), subtract another ~10 points.

**Others for context:**

| School | math (90%) | reading (90%) |
|---|---|---|
| Cedardale | 565 (547–586) | 573 (557–592) |
| Montroyal | 521 (507–537) | 530 (516–544) |
| Lynn Valley | 509 (495–522) | 521 (507–535) |
| Ridgeway | 501 (488–513) | 510 (497–523) |
| Larson | 490 (477–502) | 505 (491–518) |
| Queen Mary | 472 (457–485) | 490 (475–503) |

**Westcot − Highlands ≈ 48 math points; Highlands − Norgate ≈ 58 points**, i.e. about half to two-thirds of a (placeholder)
student SD of 90. These are differences between school averages. Plenty of students at each school would overlap.

## 6. What is solid vs speculative

* **Solid:** the *ordering* and the *relative size* of the school differences in BC-student-SD units (from FSA data); the
  school-vs-student distribution logic; the means for Canada, the OECD and the top systems (modulo verification).
* **Shaky:** BC PISA SDs (placeholder); PISA ICC (placeholder); ρ beyond grade 7 (assumption); whether FSA and PISA rank
  students alike (untestable with public data).
* **Not supported:** any claim that a school "would score 580 on PISA". The sentence you can defend is *"its students'
  average sits around the BC 90th percentile, which on BC's PISA scale is roughly the level of Singapore's national
  average"*, with all of the above attached.

## 7. What would improve it

1. BC PISA 2022 provincial SDs and percentiles (CMEC *Measuring Up* tables) → replace the `BC_SD` placeholders.
2. The OECD between-school variance share for Canada, ideally a CMEC provincial breakdown → `ICC_PISA`.
3. Any BC study linking FSA G7 to grade-10 outcomes (e.g. a Ministry longitudinal file) → replaces the ρ assumption.
4. Allow `cmec.ca`, `www2.gov.bc.ca` and `oecd.org` in the session network settings so the figures can be fetched and
   checked automatically.
