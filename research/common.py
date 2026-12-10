"""Shared loaders and helpers for the research scripts.

Run any script from /home/user/bc-catchments, e.g.  python3 research/better_score.py
Downloaded files under research/raw/ are treated as untrusted *data* (only parsed, never executed).
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent          # /home/user/bc-catchments
RES = ROOT / "research"
RAW = RES / "raw"
OUT = RES / "out"
OUT.mkdir(exist_ok=True)

FSA_2021 = RAW / "fsa_2021_26_csv" / "fsa_2021-22_to_2025-26.csv"
FSA_2017 = RAW / "fsa_2017_21_csv" / "fsa_2017-18_to_2020-21.csv"
FRASER_CSV = ROOT / "data" / "build" / "fraser.csv"
SCHOOLS_JSON = ROOT / "data" / "build" / "schools.json"
FRASER_PDF = ROOT / "data" / "raw" / "fraser" / "bc-elem-2026.pdf"
SEI_CSV = RAW / "sei_chsa_2023" / "sei_det_chsa_2023.csv"
CHSA_GEOJSON = RAW / "chsa_boundaries" / "chsa.geojson"

COUNT_COLS = ["NUMBER_EXPECTED_WRITERS", "NUMBER_WRITERS", "NUMBER_UNKNOWN",
              "NUMBER_EMERGING", "NUMBER_ONTRACK", "NUMBER_EXTENDING"]
SCORE_COLS = ["AVG_SCORE", "MEDIAN_SCORE", "STDEV_SCORE"]
TESTS = [("04", "Literacy"), ("04", "Numeracy"), ("07", "Literacy"), ("07", "Numeracy")]

# ---------------------------------------------------------------- Fraser rating formula (PDF p.20-21)
Z_MAX, Z_MIN = 2.2, -3.29
FR_MU = (0 - 10 * (Z_MIN / Z_MAX)) / (1 - Z_MIN / Z_MAX)   # ~5.993
FR_SIGMA = (10 - FR_MU) / Z_MAX                            # ~1.821


def fraser_rating_from_z(z):
    """Overall rating out of 10 from the re-standardised summary score (Appendix steps 6-8)."""
    z = np.clip(np.asarray(z, float), Z_MIN, Z_MAX)
    return np.round(FR_MU + FR_SIGMA * z, 1)


def zscore(x):
    x = np.asarray(x, float)
    return (x - np.nanmean(x)) / np.nanstd(x)


# ---------------------------------------------------------------- FSA open data
def _num(s: pd.Series):
    """Return (value, masked_flag). 'Msk' -> NaN & masked; blank count -> 0."""
    masked = s.eq("Msk")
    v = pd.to_numeric(s.where(~masked), errors="coerce")
    return v, masked


def load_fsa(path: Path = FSA_2021, level: str = "School Level") -> pd.DataFrame:
    d = pd.read_csv(path, dtype=str, encoding="cp1252")
    d = d[(d.DATA_LEVEL == level) & (d.SUB_POPULATION == "All Students")].copy()
    for c in COUNT_COLS:
        v, m = _num(d[c])
        d[c] = v.fillna(0).where(~m, np.nan)     # blank => 0 (verified: blank unknown <=> expected==writers)
        d[c + "_MSK"] = m
    for c in SCORE_COLS:
        v, m = _num(d[c])
        d[c] = v
        d[c + "_MSK"] = m
    d["YEAR"] = d.SCHOOL_YEAR.str[:4].astype(int) + 1   # 2024/2025 -> 2025 (spring of school year)
    d["TEST"] = "G" + d.GRADE.str.lstrip("0") + "_" + d.FSA_SKILL_CODE.str[:3]
    return _deduce_counts(d)


def _deduce_counts(d: pd.DataFrame) -> pd.DataFrame:
    """Fill masked counts by arithmetic where possible, otherwise keep [LO, HI] bounds.

    'Msk' is documented as "numbers fewer than 10", but the extract also applies *complementary*
    suppression (e.g. a row with 51 writers, 24 extending and both emerging and on-track masked: they
    cannot both be < 10). So a masked cell is only known to lie in [0, row total]; when two cells of an
    identity are masked we know their sum, and assume the smaller-looking one is the primary (<10) only
    for writers/unknown (non-writers are usually the small cell)."""
    d = d.copy()
    for c in COUNT_COLS:
        d[c + "_LO"] = d[c].where(d[c].notna(), 0.0)
        d[c + "_HI"] = d[c].where(d[c].notna(), d.NUMBER_EXPECTED_WRITERS.fillna(9))
    E, W, U = "NUMBER_EXPECTED_WRITERS", "NUMBER_WRITERS", "NUMBER_UNKNOWN"
    # expected = writers + unknown
    one = d[W].isna() & d[U].notna() & d[E].notna()
    d.loc[one, W] = d.loc[one, E] - d.loc[one, U]
    one = d[U].isna() & d[W].notna() & d[E].notna()
    d.loc[one, U] = d.loc[one, E] - d.loc[one, W]
    both = d[W].isna() & d[U].isna() & d[E].notna()          # assume unknown is the primary (<10) cell
    d.loc[both, U + "_HI"] = np.minimum(9, d.loc[both, E])
    d.loc[both, W + "_LO"] = d.loc[both, E] - d.loc[both, U + "_HI"]
    d.loc[both, W + "_HI"] = d.loc[both, E]
    # writers ~= emerging + ontrack + extending
    lv = ["NUMBER_EMERGING", "NUMBER_ONTRACK", "NUMBER_EXTENDING"]
    wr = d[W].fillna((d[W + "_LO"] + d[W + "_HI"]) / 2)
    nmask = d[lv].isna().sum(axis=1)
    known_sum = d[lv].sum(axis=1, min_count=0)
    rest = (wr - known_sum).clip(lower=0)
    for tgt in lv:
        one = d[tgt].isna() & (nmask == 1) & d[W].notna()
        d.loc[one, tgt] = rest[one]
        many = d[tgt].isna() & ~one
        d.loc[many, tgt + "_LO"] = 0.0
        d.loc[many, tgt + "_HI"] = rest[many]
    for c in COUNT_COLS:
        d.loc[d[c].notna(), c + "_LO"] = d[c]
        d.loc[d[c].notna(), c + "_HI"] = d[c]
    # a usable writer count for standard errors: exact if known, else midpoint of bounds
    d["N_W"] = d[W].fillna((d[W + "_LO"].clip(lower=1) + d[W + "_HI"]) / 2)
    return d


def province_stats(path: Path = FSA_2021) -> pd.DataFrame:
    """Province-total mean/SD per test-year (students), plus estimated 'emerging' cut score on the
    IRT scale assuming within-province normality: cut = mean + sd * Phi^-1(p_emerging)."""
    from scipy.stats import norm
    p = load_fsa(path, "Province Level")
    p = p[p.PUBLIC_OR_INDEPENDENT == "Province-Total"]
    lv = p.NUMBER_EMERGING + p.NUMBER_ONTRACK + p.NUMBER_EXTENDING
    p = p.assign(P_EMERG=p.NUMBER_EMERGING / lv, P_EXT=p.NUMBER_EXTENDING / lv,
                 NONPART=p.NUMBER_UNKNOWN / p.NUMBER_EXPECTED_WRITERS)
    p["CUT_EMERG"] = p.AVG_SCORE + p.STDEV_SCORE * norm.ppf(p.P_EMERG)
    return p[["YEAR", "TEST", "AVG_SCORE", "STDEV_SCORE", "NUMBER_EXPECTED_WRITERS", "NUMBER_WRITERS",
              "P_EMERG", "P_EXT", "NONPART", "CUT_EMERG"]].reset_index(drop=True)


# ---------------------------------------------------------------- names & matching
_DROP = {"elementary", "elem", "school", "community", "the", "ecole", "l", "de", "des", "du", "la", "le",
         "jr", "junior", "and", "of"}


def norm_name(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    s = s.replace("&", " and ").replace("saint ", "st ").replace("st.", "st ")
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    toks = [t for t in s.split() if t not in _DROP]
    return " ".join(toks)


def load_schools() -> list[dict]:
    return json.loads(SCHOOLS_JSON.read_text())


def match_fsa_to_bcgw(fsa_schools: pd.DataFrame, min_score: float = 90) -> pd.DataFrame:
    """fsa_schools: one row per SCHOOL_NUMBER with SCHOOL_NAME, PUBLIC_OR_INDEPENDENT.
    Strategy: candidate BCGW schools in the same geographic district (first 3 digits of the MINCODE)
    and same sector; rapidfuzz token_sort_ratio on normalised names; accept if >= min_score and the
    runner-up is clearly worse (avoid 'St Joseph' style ambiguity)."""
    from rapidfuzz import fuzz
    sch = load_schools()
    by_sd: dict[int, list[dict]] = {}
    for s in sch:
        s["_n"] = norm_name(s["name"])
        by_sd.setdefault(int(s["sd"]) if s.get("sd") is not None else -1, []).append(s)
    rows = []
    for r in fsa_schools.itertuples():
        sd = int(r.SCHOOL_NUMBER[:3])
        indep = r.PUBLIC_OR_INDEPENDENT == "Independent School"
        cands = [s for s in by_sd.get(sd, []) if (s["category"] == "Independent School") == indep]
        n = norm_name(r.SCHOOL_NAME)
        scored = sorted(((max(fuzz.token_sort_ratio(n, s["_n"]), fuzz.ratio(n, s["_n"]),
                                 0.92 * fuzz.token_set_ratio(n, s["_n"])), s) for s in cands),
                        key=lambda t: -t[0])
        best = scored[0] if scored else (0, None)
        second = scored[1][0] if len(scored) > 1 else 0
        ok = best[1] is not None and best[0] >= min_score and (best[0] - second >= 5 or best[0] == 100 and second < 100)
        s = best[1] if ok else None
        rows.append(dict(SCHOOL_NUMBER=r.SCHOOL_NUMBER, bcgw_id=s["id"] if s else None,
                         bcgw_name=s["name"] if s else None, city=s["locality"] if s else None,
                         lat=s["lat"] if s else np.nan, lon=s["lon"] if s else np.nan,
                         efi=s.get("efi") if s else None, francophone=s.get("francophone") if s else None,
                         fraser=s.get("fraser") if s else None, match_score=best[0]))
    m = pd.DataFrame(rows)
    # one FSA school per BCGW id: keep the best-scoring claimant, unlink the rest
    m["_rk"] = m.groupby("bcgw_id")["match_score"].rank(ascending=False, method="first")
    lose = m.bcgw_id.notna() & (m._rk > 1)
    for c in ["bcgw_id", "bcgw_name", "city", "efi", "francophone", "fraser"]:
        m.loc[lose, c] = None
    m.loc[lose, ["lat", "lon"]] = np.nan
    return m.drop(columns="_rk")


def load_fraser() -> pd.DataFrame:
    f = pd.read_csv(FRASER_CSV)
    n = len(f)
    f["pct"] = 100 * (n - f["rank"]) / (n - 1)
    f["pct5"] = 100 * (n - f["rank5"]) / (n - 1)   # same transform the app uses (schools.json)
    return f


# ---------------------------------------------------------------- SES covariate (BC Socioeconomic Index, CHSA level)
def sei_for_points(lat, lon) -> pd.DataFrame:
    """Point-in-polygon lookup of the CHSA containing each (lat, lon) and its 2023 B.C. Socioeconomic
    Index (BC Stats, BC Data Catalogue). Returns CHSA code/name, SEI_INDEX_0_100 and ECON_0_100.
    Higher = more advantaged. NaN where the point is missing or outside every CHSA."""
    from shapely.geometry import Point, shape
    from shapely.strtree import STRtree
    gj = json.loads(CHSA_GEOJSON.read_text())
    polys = [shape(f["geometry"]) for f in gj["features"]]
    codes = [f["properties"]["CMNTY_HLTH_SERV_AREA_CODE"] for f in gj["features"]]
    names = [f["properties"]["CMNTY_HLTH_SERV_AREA_NAME"] for f in gj["features"]]
    tree = STRtree(polys)
    sei = pd.read_csv(SEI_CSV, dtype={"CHSA_UID": str}).set_index("CHSA_UID")
    out = []
    for la, lo in zip(lat, lon):
        rec = dict(chsa=None, chsa_name=None, sei=np.nan, sei_econ=np.nan)
        if pd.notna(la) and pd.notna(lo):
            p = Point(lo, la)
            for i in tree.query(p):
                if polys[i].contains(p):
                    c = codes[i]
                    rec.update(chsa=c, chsa_name=names[i])
                    if c in sei.index:
                        rec.update(sei=sei.at[c, "SEI_INDEX_0_100"], sei_econ=sei.at[c, "ECON_0_100"])
                    break
        out.append(rec)
    return pd.DataFrame(out)
