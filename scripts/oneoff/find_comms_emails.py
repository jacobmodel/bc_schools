"""Find each school district's communications email on its own website (a few pages per site, 1 request/second).
In:  data/private/district_contacts.csv   Out: data/private/comms_candidates.json
Ranks addresses: communications@/comms@/media@ style mailboxes first, then any address within ~250 characters
of the word "Communications" on a contact/communications page."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import ROOT
import csv, json, re, sys, time, html
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests

OUT = ROOT / "data/private/comms_candidates.json"
UA = {"User-Agent": "Mozilla/5.0 (school catchment map; contact lookup)"}
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
LINK = re.compile(r'<a\b[^>]*href=["\']([^"\'#]+)["\'][^>]*>(.*?)</a>', re.I | re.S)
WANT = re.compile(r"communicat|media|contact|district.?office|staff.?directory|directory|departments?|about|our.?district|news", re.I)
SITE = {"365.sd58.bc.ca": "sd58.bc.ca", "viw.sd84.bc.ca": "sd84.bc.ca", "wvschools.ca": "westvancouverschools.ca"}
TRY = ["/contact", "/contact-us", "/communications", "/district/communications", "/about/contact-us"]


def text_of(h):
    h = re.sub(r"<(script|style)\b.*?</\1>", " ", h, flags=re.S | re.I)
    h = re.sub(r'href=["\']mailto:([^"\'?]+)[^"\']*["\']', lambda m: f">{m.group(1)}<", h, flags=re.I)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)))


def get(s, url):
    time.sleep(1.0)
    try:
        r = s.get(url, timeout=20, headers=UA, allow_redirects=True)
        if r.status_code == 200 and "html" in r.headers.get("content-type", ""):
            return r.url, r.text
    except Exception as e:
        print("   ", url, type(e).__name__)
    return None, None


def score(email, ctx, url):
    e = email.lower()
    if re.search(r"^(communications?|comms|media|communicate|info|information|webmaster|publicaffairs|engagement)", e.split("@")[0]):
        base = 3 if re.search(r"^(communications?|comms|media|communicate|publicaffairs)", e) else 2
    else:
        base = 0
    if re.search(r"communicat", ctx, re.I):
        base += 2
    if re.search(r"communicat", url, re.I):
        base += 1
    return base


def main():
    rows = list(csv.DictReader(open(ROOT / "data/private/district_contacts.csv")))
    done = json.load(open(OUT)) if OUT.exists() else {}
    s = requests.Session()
    for r in rows:
        sd = r["sd"]
        if sd in done and "--redo" not in sys.argv:
            continue
        dom = SITE.get(r["to_email"].split("@")[1].lower(), r["to_email"].split("@")[1].lower())
        print(sd, r["district"], dom, flush=True)
        start, home = None, None
        for base in (f"https://www.{dom}/", f"https://{dom}/"):
            start, home = get(s, base)
            if home:
                break
        if not home:
            done[sd] = {"domain": dom, "error": "site not reachable", "cands": []}
            continue
        host = urlparse(start).netloc
        queue, seen, pages = [], {start}, [(start, home)]
        for href, label in LINK.findall(home):
            u = urljoin(start, href)
            if urlparse(u).netloc == host and WANT.search(href + " " + re.sub(r"<[^>]+>", " ", label)) and u not in seen:
                pri = 0 if re.search(r"communicat", href + label, re.I) else 1 if re.search(r"contact", href + label, re.I) else 2
                queue.append((pri, u)); seen.add(u)
        for p in TRY:
            u = urljoin(start, p)
            if u not in seen:
                queue.append((1.5, u)); seen.add(u)
        queue.sort()
        for _, u in queue[:8]:
            fu, h = get(s, u)
            if h:
                pages.append((fu, h))
        cands = {}
        for u, h in pages:
            t = text_of(h)
            for m in EMAIL.finditer(t):
                em = m.group(0).strip(".").lower()
                if em.endswith((".png", ".jpg", ".gif", ".svg", ".webp")):
                    continue
                ctx = t[max(0, m.start() - 250): m.end() + 120]
                sc = score(em, ctx, u)
                if em not in cands or sc > cands[em]["score"]:
                    cands[em] = {"email": em, "score": sc, "page": u, "context": ctx.strip()[-300:]}
        best = sorted(cands.values(), key=lambda c: -c["score"])
        done[sd] = {"domain": dom, "site": start, "pages": len(pages), "cands": best[:8]}
        top = best[0] if best else None
        print("   ", len(pages), "pages;", (top["email"], top["score"]) if top else "no email", flush=True)
        json.dump(done, open(OUT, "w"), indent=1)
    json.dump(done, open(OUT, "w"), indent=1)


if __name__ == "__main__":
    main()
