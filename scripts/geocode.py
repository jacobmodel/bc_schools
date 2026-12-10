"""BC Address Geocoder with a SQLite cache and ~1 req/s throttle.

python geocode.py "1750 Mathers Ave, West Vancouver"   → prints JSON
Accepts score >= 90. Strips unit/lot tokens. Flags boat-access / island addresses.
"""
import json, re, sqlite3, sys, time, urllib.parse
from common import PRIVATE, http_get

MIN_SCORE = 90
URL = "https://geocoder.api.gov.bc.ca/addresses.json?"
BOAT = re.compile(r"\b(indian arm|boat access|water access|passage island|bowyer island|keats island|"
                  r"gambier island|bowen bay island|pasley island|anvil island|island)\b", re.I)
UNIT = [re.compile(p, re.I) for p in (
    r"^\s*#\s*[\w-]+\s*[-,]?\s*", r"^\s*(unit|suite|apt|ph|th)\s*[\w-]+\s*[-,]?\s*",
    r"\(\s*lot\s*[\w-]+\s*\)", r"\blot\s+\d+\b", r"^\s*\d+[a-z]?\s*-\s*(?=\d)", r"\bsl\s*\d+\b")]
_last = [0.0]


def clean(addr):
    a = addr
    for p in UNIT:
        a = p.sub(" ", a)
    a = re.sub(r"\s+,", ",", re.sub(r"\s+", " ", a))
    return a.strip(" ,")


def _db():
    PRIVATE.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(PRIVATE / "geocode_cache.sqlite")
    db.execute("create table if not exists g (q text primary key, lat real, lon real, score int, full text, t real)")
    return db


def geocode(addr, db=None):
    """Return dict(lat, lon, score, full, cleaned, status) — status ok | low-score | boat-access | error."""
    db = db or _db()
    q = clean(addr)
    if BOAT.search(addr):
        return {"cleaned": q, "status": "boat-access"}
    row = db.execute("select lat, lon, score, full from g where q=?", (q.lower(),)).fetchone()
    if row is None:
        wait = 1.0 - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        try:
            d = json.loads(http_get(URL + urllib.parse.urlencode(
                {"addressString": q, "maxResults": 1, "outputSRS": 4326, "brief": "true"})))
        except Exception as e:
            return {"cleaned": q, "status": "error", "error": str(e)}
        f = (d.get("features") or [None])[0]
        if f:
            lon, lat = f["geometry"]["coordinates"]
            row = (lat, lon, f["properties"].get("score", 0), f["properties"].get("fullAddress", ""))
        else:
            row = (None, None, 0, "")
        db.execute("insert or replace into g values (?,?,?,?,?,?)", (q.lower(), *row, time.time()))
        db.commit()
    lat, lon, score, full = row
    st = "ok" if lat is not None and score >= MIN_SCORE else "low-score"
    return {"lat": lat, "lon": lon, "score": score, "full": full, "cleaned": q, "status": st}


if __name__ == "__main__":
    print(json.dumps(geocode(" ".join(sys.argv[1:])), indent=1))
