"""Pick ranges to open from saved School Locator street pages: every range on short streets (16 or fewer),
every other range plus each side's first and last on long ones. Usage: wv_pick.py out.json page.html [...]"""
import json, re, sys
picks = {}
for path in sys.argv[2:]:
    s = open(path, errors="replace").read()
    pk = []
    for side in ("even", "odd"):
        m = re.search(r'<ul class="%s">(.*?)</ul>' % side, s, re.S)
        R = [(int(a), int(b)) for a, b in re.findall(r"StreetRange=(\d+)%20%2D%20(\d+)", m.group(1))] if m else []
        tot = len(re.findall(r"StreetRange=", s))
        pk += [[side, a, b] for i, (a, b) in enumerate(R) if tot <= 16 or i % 2 == 0 or i == len(R) - 1]
    picks[path] = pk
    print(path.split("/")[-1], len(pk), "of", len(re.findall(r"StreetRange=", s)))
json.dump(picks, open(sys.argv[1], "w"))
