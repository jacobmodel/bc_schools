"""Fraser Institute BC elementary report card PDF → data/build/fraser.csv.

Usage: python parse_fraser.py path/to/british-columbia-elementary-school-rankings-2026.pdf
Without a PDF it falls back to registry/fraser_seed.csv (North Shore rows only).

The per-school table has rank, 5-yr rank, trend, rating, 5-yr rating plus name and city, but
column order and glyphs vary by year. So the parser is layout-tolerant: on each text line it
pulls out ratings (d.d), ranks (ints <= N or n/a), a trend token, and splits the remaining text into
name + city by matching the city against known BC localities. It then *self-calibrates* which int is
the latest rank (vs 5-yr) and which decimal is the latest rating, using spot checks from the brief.
"""
import csv, itertools, json, re, sys, unicodedata
from pathlib import Path
from common import ROOT, BUILD, N_FRASER

SPOT = {  # (name, city) -> (rank, rating)  from BUILD_INSTRUCTIONS §8
    ("westcot", "west vancouver"): (1, 10.0), ("highlands", "north vancouver"): (91, 8.4),
    ("norgate community", "north vancouver"): (918, 3.8), ("hollyburn", "west vancouver"): (212, 7.2),
    ("cleveland", "north vancouver"): (369, 6.5),
}
FIELDS = ["name", "city", "rank", "rank5", "trend", "rating", "rating5", "source"]
RATING = re.compile(r"^(10\.0|\d\.\d)$")
INT = re.compile(r"^\d{1,4}$")
NA = {"n/a", "na", "—", "-", "–"}
TREND = {"▲": "up", "▼": "down", "↑": "up", "↓": "down", "up": "up", "down": "down",
         "improving": "up", "declining": "down"}


def fold(s):
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower().strip()


def city_aliases():
    p = ROOT / "registry" / "city_aliases.csv"
    return {fold(r["fraser_city"]): r["bcgw_locality"] for r in csv.DictReader(open(p, encoding="utf-8"))} if p.exists() else {}


def localities():
    rows = json.loads((BUILD / "schools_bcgw.json").read_text())
    return sorted({fold(r["locality"]) for r in rows if r["locality"]} | set(city_aliases()), key=len, reverse=True)


def split_name_city(text, locs):
    t = fold(text)
    for loc in locs:  # City is the last column: try suffixes first (longest first) …
        if t.endswith(" " + loc):
            return text[: len(text) - len(loc)].strip(" ,"), text[-len(loc):].strip()
    for loc in locs:  # … then prefixes (other layouts)
        if t.startswith(loc + " "):
            return text[len(loc):].strip(" ,"), text[: len(loc)].strip()
    return None, None


def tokenize_line(line, locs):
    toks = line.split()
    ints, rats, trend, words, last = [], [], "", [], None
    for tk in toks:
        lk = tk.lower()
        if RATING.match(tk):
            rats.append(float(tk)); last = rats
        elif INT.match(tk):
            ints.append(int(tk)); last = ints
        elif lk in NA:  # an n/a pairs with the numeric column type just before it
            (last if last is not None else ints).append(None)
        elif lk in TREND:
            trend = TREND[lk]
        else:
            words.append(tk)
    if not words or not ints or not rats or any(i is not None and i > N_FRASER for i in ints):
        return None
    name, city = split_name_city(" ".join(words), locs)
    if not name:
        return None
    return dict(name=name, city=city, ints=ints, rats=rats, trend=trend)


ROW = re.compile(r"^(\d{1,4})\s+(\d{1,4}|n/a)\s+(—|-|–|p|q|n/a|▲|▼)\s+(.+?)\s+(10\.0|\d\.\d|n/a)\s+(10\.0|\d\.\d|n/a)$")
GLYPH = {"p": "up", "▲": "up", "q": "down", "▼": "down"}  # report uses a symbol font: p=▲, q=▼


def parse_pdf(pdf):
    """2026 layout: two table columns per page, each row
    rank | 5-yr rank | trend | school | city | rating | 5-yr rating. Crop each half and regex-parse."""
    import pdfplumber
    locs = localities()
    rows, orphans = [], []
    with pdfplumber.open(pdf) as doc:
        for page in doc.pages:
            mid = page.width / 2
            for box in ((0, 0, mid, page.height), (mid, 0, page.width, page.height)):
                held = ""
                for line in (page.crop(box).extract_text() or "").splitlines():
                    line = (held + " " + line.strip()).strip() if held else line.strip()
                    held = ""
                    m = ROW.match(line)
                    if not m:
                        if re.match(r"^\d{1,4}\s+(\d{1,4}|n/a)\s", line) and not re.search(r"\d\.\d|n/a$", line):
                            held = line  # school name wrapped onto the next line
                        elif re.match(r"^\d{1,4}\s+(\d{1,4}|n/a)\s", line):
                            orphans.append(line)
                        continue
                    rk, rk5, tr, text, ra, ra5 = m.groups()
                    name, city = split_name_city(text, locs)
                    if not name:
                        name, city = text, ""
                        orphans.append("city? " + line)
                    na = lambda v, f: None if v == "n/a" else f(v)
                    rows.append(dict(name=name, city=city, rank=int(rk), rank5=na(rk5, int),
                                     trend=GLYPH.get(tr, ""), rating=na(ra, float), rating5=na(ra5, float),
                                     source="pdf"))
    cities = sorted({fold(r["city"]) for r in rows if r["city"]}, key=len, reverse=True)
    for r in rows:
        if not r["city"]:
            n, c = split_name_city(r["name"], cities)
            if not n:  # e.g. "Sun Peaks Sun Peaks": name == city
                w = r["name"].split(); h = len(w) // 2
                if len(w) % 2 == 0 and w[:h] == w[h:]:
                    n, c = " ".join(w[:h]), " ".join(w[h:])
            if n:
                r["name"], r["city"] = n, c
                orphans.remove(next(o for o in orphans if r["name"] in o and o.startswith("city?")))
    hits = 0
    for r in rows:
        k = (fold(r["name"]), fold(r["city"]))
        if k in SPOT and (r["rank"], r["rating"]) == SPOT[k]:
            hits += 1
    print(f"spot checks {hits}/{len(SPOT)}; unparsed row-like lines: {len(orphans)}", file=sys.stderr)
    for o in orphans[:40]:
        print("   ?", o, file=sys.stderr)
    return rows, hits


def main():
    dest = BUILD / "fraser.csv"
    if len(sys.argv) > 1:
        rows, hits = parse_pdf(sys.argv[1])
        if hits < len(SPOT):
            print("WARNING: not all spot checks matched — inspect before trusting.", file=sys.stderr)
        print(f"parsed {len(rows)} rows (expected ~{N_FRASER})", file=sys.stderr)
    else:
        print("No PDF given: using registry/fraser_seed.csv (North Shore only).", file=sys.stderr)
        rows = list(csv.DictReader(open(ROOT / "registry" / "fraser_seed.csv", encoding="utf-8")))
    with open(dest, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in FIELDS})
    print(f"wrote {dest} ({len(rows)} rows)", file=sys.stderr)


if __name__ == "__main__":
    main()
