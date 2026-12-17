"""Open chosen range links from School Locator street pages the user saved (their search, their CAPTCHA), at a human
pace, and keep only the schools each range is assigned to. Never starts a new search. Pages are not kept (they also
list school staff).  Usage: python3 scripts/locator_fetch.py <sd> picks.json  ->  appends to data/raw/<sd>/locator_answers.csv
Pick ranges with: python3 scripts/wv_pick.py picks.json data/raw/<sd>/locator/*.html
picks.json: {"<saved range page>": [["even", 4290, 4364], ...], ...}"""
import csv, html, json, re, sys, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
SD = int(sys.argv[1])
sys.path.insert(0, str(ROOT / "scripts"))
from locator_cfg import cfg
MULTI = bool(cfg(SD).get("multi_city"))   # rows store "STREET|CITY"
OUT = ROOT / f"data/raw/{SD}/locator_answers.csv"
picks = json.load(open(sys.argv[2]))
have = set()
if OUT.exists():
    have = {(r["street"], r["side"], r["from"], r["to"]) for r in csv.DictReader(open(OUT))}
new = OUT.exists()
fh = open(OUT, "a", newline=""); w = csv.writer(fh)
if not new:
    w.writerow(["street", "side", "from", "to", "elementary", "secondary", "detail"])
for page, ranges in picks.items():
    s = open(ROOT / page, errors="replace").read()
    street = re.search(r"address ranges associated with <strong>([^<]+)</strong>", s).group(1)
    cm = re.search(r"associated with <strong>[^<]+</strong> in <strong>([^<]+)</strong>", s)
    if MULTI and cm:   # one street name can exist in several cities (David Ave: Coquitlam and Port Moody)
        street = f"{street}|{cm.group(1)}"
    for side, a, b in ranges:
        if (street, side, str(a), str(b)) in have:
            continue
        blk = re.search(r'<ul class="%s">(.*?)</ul>' % side, s, re.S).group(1)
        u = next(html.unescape(x) for x in re.findall(r'href="([^"]+)"', blk) if f"StreetRange={a}%20%2D%20{b}&" in x)
        page_html = urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"}), timeout=30).read().decode("utf-8", "replace")
        t = re.sub(r"<script.*?</script>|<style.*?</style>", "", page_html, flags=re.S)
        t = html.unescape(re.sub(r"<[^>]+>", "\n", t)); t = re.sub(r"\n\s*\n+", "\n", t)
        m = re.search(r"Click on a school below.*?\n(.*?)School Information", t, re.S)
        if not m:
            print(f"  {street} {side} {a}-{b}: no result (session expired?)"); w.writerow([street, side, a, b, "", "", "no result"]); continue
        lines = [l.strip() for l in m.group(1).split("\n") if l.strip()]
        groups, cur = {}, None
        for l in lines:
            if l in ("Elementary", "Secondary", "Middle", "Primary", "District Wide School", "Alternate"):
                cur = l; continue
            gm = re.match(r"^([K\d]+\s*-\s*\d+)\s+(.*)$", l)
            if cur and gm:
                groups.setdefault(cur, []).append(f"{gm.group(1).replace(' ', '')} {gm.group(2)}")
        el = "; ".join(groups.get("Primary", []) + groups.get("Elementary", []))
        sec = "; ".join(groups.get("Secondary", []))
        w.writerow([street, side, a, b, el, sec, json.dumps(groups)]); fh.flush()
        print(f"  {street:<14} {side:<4} {a}-{b}: {el}  |  {sec}")
        time.sleep(4)
fh.close()
