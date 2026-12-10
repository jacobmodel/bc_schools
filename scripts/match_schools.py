"""Fuzzy-join Fraser rows ↔ BCGW schools → data/build/schools.json + data/build/match_report.md."""
import csv, json, re, sys
from rapidfuzz import fuzz
from common import ROOT, BUILD, percentile, dump_json
from parse_fraser import fold, city_aliases

PREFIX = re.compile(r"\b(ecole|l'ecole|elementary|elem|school|community|ch'axay|the)\b")
CLOSED = re.compile(r"\s*\(closed\)\s*", re.I)


def norm(s):
    s = fold(s).replace("’", "'")
    s = re.sub(r"[^a-z0-9' ]+", " ", s)
    s = PREFIX.sub(" ", s)
    return re.sub(r"\s+", " ", s).strip()


def num(v, f=int):
    return None if v in (None, "") else f(v)


def load_overrides():
    rows = [r for r in csv.reader(open(ROOT / "registry" / "name_overrides.csv", encoding="utf-8"))
            if r and not r[0].startswith("#")]
    hdr, body = rows[0], rows[1:]
    return [dict(zip(hdr, r)) for r in body]


def main():
    schools = json.loads((BUILD / "schools_bcgw.json").read_text())
    fraser = list(csv.DictReader(open(BUILD / "fraser.csv", encoding="utf-8")))
    ov = {(fold(o["key_or_fraser_name"]), fold(o["fraser_city"])): o["bcgw_name"]
          for o in load_overrides() if o["kind"] == "fraser"}
    aliases = city_aliases()
    by_loc = {}
    for s in schools:
        by_loc.setdefault(fold(s["locality"] or ""), []).append(s)
    by_name = {}
    for s in schools:
        by_name.setdefault(s["name"], []).append(s)

    matched, unmatched, ambiguous = [], [], []
    for fr in fraser:
        closed = bool(CLOSED.search(fr["name"]))
        key = (fold(fr["name"]), fold(fr["city"]))
        city = fold(aliases.get(fold(fr["city"]), fr["city"]))
        cands = by_loc.get(city, [])
        hit, how = None, ""
        if key in ov:
            hs = [s for s in by_name.get(ov[key], [])]
            hit, how = (hs[0], "override") if hs else (None, "override-missing")
        else:
            fn = norm(CLOSED.sub(" ", fr["name"]))
            raw = fold(CLOSED.sub(" ", fr["name"]))
            scored = sorted(((fuzz.token_set_ratio(fn, norm(s["name"])),
                              fuzz.ratio(fn, norm(s["name"])) * 1000 + fuzz.ratio(raw, fold(s["name"])), s)
                             for s in cands if "Secondary" != s["level"]), key=lambda t: (t[0], t[1]), reverse=True)
            if scored and scored[0][0] >= 90:
                if len(scored) > 1 and scored[1][0] == scored[0][0] and scored[1][1] == scored[0][1]:
                    ambiguous.append((fr, [scored[0][2]["name"], scored[1][2]["name"]]))
                else:
                    hit, how = scored[0][2], f"fuzzy {scored[0][0]:.0f}"
        if hit is None:
            fr["_closed"] = closed
            unmatched.append(fr)
            continue
        rank, rank5 = num(fr["rank"]), num(fr["rank5"])
        hit["fraser"] = {"name": fr["name"], "rank": rank, "rank5": rank5, "trend": fr["trend"] or None,
                         "rating": num(fr["rating"], float), "rating5": num(fr["rating5"], float),
                         "pct": percentile(rank), "pct5": percentile(rank5), "source": fr.get("source", "")}
        matched.append((fr, hit, how))

    dump_json(schools, BUILD / "schools.json")
    pub_elem = [s for s in schools if s["category"] == "Public School" and "Elementary" in (s["level"] or "")
                and s["facility"] == "Standard School"]
    seed_only = all(fr.get("source", "").startswith("brief") for fr in fraser)
    lines = ["# Fraser ↔ BCGW match report", "",
             f"- Fraser rows: {len(fraser)}{' (SEED ONLY — North Shore; attach the PDF for province-wide)' if seed_only else ''}",
             f"- Matched: {len(matched)} ({100*len(matched)/max(1,len(fraser)):.1f}%)",
             f"- Unmatched: {len(unmatched)} (of which closed: {sum(1 for r in unmatched if r.get('_closed'))}); ambiguous: {len(ambiguous)}",
             f"- Matched excluding closed schools: {100*len(matched)/max(1,len(fraser)-sum(1 for r in unmatched if r.get('_closed'))):.1f}%",
             f"- BCGW public standard elementary schools: {len(pub_elem)}; with a rank: "
             f"{sum(1 for s in pub_elem if s.get('fraser'))}", "",
             "## Unmatched Fraser rows", ""] + [f"- {r['name']} ({r['city']}) rank {r['rank']}" + (" — closed, not in BCGW (expected)" if r.get("_closed") else "") for r in unmatched] + \
            ["", "## Ambiguous", ""] + [f"- {r['name']} ({r['city']}): {c}" for r, c in ambiguous] + \
            ["", "## Matches", "", "| Fraser | City | Rank | BCGW | SD | How |", "|---|---|---|---|---|---|"] + \
            [f"| {fr['name']} | {fr['city']} | {fr['rank']} | {s['name']} | {s['sd']} | {how} |" for fr, s, how in matched]
    (BUILD / "match_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[:7]), file=sys.stderr)


if __name__ == "__main__":
    main()
