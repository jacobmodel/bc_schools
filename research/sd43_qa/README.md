# SD43 (Coquitlam) locator-map QA, December 2026 — not applied

`locator_near_prior.patch` adds `prior_nearest`, `prior_weight=2`, `far_m=400` to SD43 in `scripts/locator_cfg.py`
and a few lines in `scripts/locator_blocks.py`: the nearest school is a weak vote everywhere, and any unit more than
400 m from every answer takes its nearest school. Leave-one-street-out: 74.3% -> 79.1% (mean per street 74.6 -> 79.2).
Biggest gains Ravine Dr, Citadel Dr, Mariner Way, Kingsway Ave; regressions St Johns St (Port Moody) -17, Harbour Dr -5,
Shaughnessy St -5. Settings were tuned on the same CV, so the gain may be slightly optimistic (neighbours 78-79%).
Apply with `git apply research/sd43_qa/locator_near_prior.patch`, then rerun locator_blocks.py 43 and the build.
