"""Trace catchments from a screenshot of a district's public boundary map (one colour-filled area per catchment).

Only the rendered pixels are used: each filled area becomes a polygon, placed on the map with the Web Mercator
street-tile grid the page itself draws (tile z/x/y and its on-screen position). No map data is read from the page.

Usage: python3 scripts/tracing/trace_raster_map.py SD LEVEL shot.png[,detail.png ...] view.json[,detail.view.json ...] out.geojson ['[[lon, lat, "School", ...], ...]']
  several frames of one layer (a whole-district view, then closer views of towns): each place is taken from the
  sharpest frame that covers it, and pieces of a closer frame that hold no school are named from the first frame
  the optional last argument holds fixes read off the labelled map (see "Fixes" below)
  view.json: [[tile_url, x_px, y_px, width_px], ...] relative to the screenshot's top-left
Writes polygons named after the BC school (from data/build/schools.json) whose location falls inside them."""
import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import ROOT
import json, math, re, sys
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage
from rasterio import features
from shapely.geometry import shape, Point, mapping
from shapely.ops import unary_union
from shapely import transform as _tf
transform = lambda f, g: _tf(g, lambda xy: np.column_stack(f(xy[:, 0], xy[:, 1])))

sd, level, PNGS, VIEWS, outp = int(sys.argv[1]), sys.argv[2], sys.argv[3].split(","), sys.argv[4].split(","), sys.argv[5]
OPTIONS = json.loads(sys.argv[6]) if len(sys.argv) > 6 else []
import province  # noqa: E402  (school lists and level rules)


def trace(png, viewp, ref=None):
    """One frame: returns ({school: [lon/lat polygons]}, {school: note}, frame outline in lon/lat, metres per pixel)."""
    img = np.asarray(Image.open(png).convert("RGB")).astype(int)
    H, W, _ = img.shape
    r, g, b = img[..., 0], img[..., 1], img[..., 2]
    grey = (abs(r - g) < 6) & (abs(g - b) < 6)
    bg = (abs(r - 221) <= 3) & (abs(g - 221) <= 3) & (abs(b - 221) <= 3)  # the empty map's exact grey (tiles are off);
    # pale fills can sit close to it (Kamloops draws one in 214,218,220), so nothing wider counts as empty
    white = (r > 244) & (g > 244) & (b > 244)             # label halos
    stroke = (b > 120) & (r < 110) & (g < 110)            # boundary lines
    dark = (r + g + b) < 300                              # label text, school dots, controls
    fill = ~bg & ~stroke & ~dark & ~white

    # 1. group fill pixels by colour, then split each colour into connected pieces
    q = (r // 6) * 10000 + (g // 6) * 100 + (b // 6)
    cols, counts = np.unique(q[fill], return_counts=True)
    keep = cols[counts > 400]                             # anti-aliased edge colours are rare; drop them
    lab = np.zeros((H, W), np.int32)
    pieces = []                                           # (colour, pixel count)
    for c in keep:
        m = fill & (q == c)
        m = ndimage.binary_opening(m, iterations=1)
        cc, n = ndimage.label(m)
        for i in range(1, n + 1):
            mm = cc == i
            if mm.sum() < 300:                            # ~0.02 km2: specks
                continue
            pieces.append((int(c), int(mm.sum())))
            lab[mm] = len(pieces)

    # 2. give line, text and edge pixels inside the drawn area to the nearest piece (closes the gaps the lines leave)
    area = ~bg
    area = ndimage.binary_closing(area, iterations=2)
    dist, idx = ndimage.distance_transform_edt(lab == 0, return_distances=True, return_indices=True)
    full = lab[idx[0], idx[1]]
    full[~area | (dist > 6)] = 0                          # only line-width gaps; far pixels are map furniture (scale bar, credits)

    import os
    if os.environ.get("DEBUG_PNG"):                      # pieces numbered, to tell which is which against the labelled map
        from PIL import ImageDraw
        rng = np.random.default_rng(1); pal = rng.integers(60, 230, (len(pieces) + 1, 3)); pal[0] = 255
        dimg = Image.fromarray(pal[full].astype(np.uint8)).resize((W // 4, H // 4), Image.NEAREST); d = ImageDraw.Draw(dimg)
        for k in range(1, len(pieces) + 1):
            ys, xs = np.nonzero(full[::4, ::4] == k)
            if len(xs):
                i = len(xs) // 2; d.text((int(np.median(xs)), int(np.median(ys))), str(k), fill=(0, 0, 0))
        dimg.save(os.environ["DEBUG_PNG"])

    # 3. pixels -> lon/lat with the tile grid
    view = json.load(open(viewp))
    z, tx, ty = map(int, re.search(r"/(\d+)/(\d+)/(\d+)\.png", view[0][0]).groups())
    ox, oy, tw = view[0][1], view[0][2], view[0][3]
    for u, x, y, w in view[1:]:                           # every tile must agree with the first: a check on the grid
        zz, xx, yy = map(int, re.search(r"/(\d+)/(\d+)/(\d+)\.png", u).groups())
        assert zz == z and abs((x - ox) / tw - (xx - tx)) < 0.02 and abs((y - oy) / tw - (yy - ty)) < 0.02, u
    n2 = 2 ** z


    def px2ll(px, py, *_):
        gx = tx + (np.asarray(px) - ox) / tw
        gy = ty + (np.asarray(py) - oy) / tw
        lon = gx / n2 * 360 - 180
        lat = np.degrees(np.arctan(np.sinh(np.pi * (1 - 2 * gy / n2))))
        return lon, lat


    m_per_px = 40075016.7 * math.cos(math.radians(px2ll(W / 2, H / 2)[1])) / n2 / tw
    print(f"SD{sd} {level}: zoom {z}, {m_per_px:.1f} m per pixel, {len(pieces)} pieces")

    geoms = {}
    for gj, v in features.shapes(full.astype(np.int32), mask=full > 0):
        geoms.setdefault(int(v), []).append(shape(gj))
    geoms = {k: transform(px2ll, unary_union(v).simplify(0.6)) for k, v in geoms.items()}

    # 4. name each piece after the school inside it; pieces without a school join the same-coloured piece that has one
    #    (islands), else the neighbour they share the longest border with
    sch = province.schools(sd, level)
    own, notes = {}, {}
    def ll2px(lon, lat):
        gx = (lon + 180) / 360 * n2
        gy = (1 - math.log(math.tan(math.radians(lat)) + 1 / math.cos(math.radians(lat))) / math.pi) / 2 * n2
        return ox + (gx - tx) * tw, oy + (gy - ty) * tw


    # Fixes read off the labelled map, each naming a point inside the area (lon, lat: the same for any capture):
    #   [lon, lat, "School"]            the area belongs to this school (its label is hidden, or its school sits elsewhere)
    #   [lon, lat, "School A", "B"]     an option area: families choose either; drawn into both, with a note
    #   [lon, lat, "drop", "why"]       an area for a school BC's list lacks: left out rather than given to a neighbour
    for lon, lat, *names in OPTIONS:
        x, y = ll2px(lon, lat)
        if not (0 <= x < W and 0 <= y < H):
            continue                                  # this fix is outside this frame
        k = int(full[int(round(y)), int(round(x))])
        assert k or ref is not None, f"no traced area at {lon}, {lat}"
        if not k:
            continue
        if names[0] == "drop":
            own[k] = ("drop", names[1]); print(f"  piece {k} left out: {names[1]}"); continue
        assert all(any(s["name"] == n for s in sch) for n in names), names
        if len(names) == 1:
            own[k] = names[0]; continue
        own[k] = ("option", names)
        for a in names:
            notes[a] = "Includes an option area where families can choose " + " or ".join(names) + "."
    for k, gm in geoms.items():
        if k in own:
            continue
        inside = [s for s in sch if gm.buffer(0.0002).contains(Point(s["lon"], s["lat"]))]
        if len(inside) == 1:
            own[k] = inside[0]["name"]
        elif len(inside) > 1:
            print(f"  piece {k}: {len(inside)} schools inside ({', '.join(s['name'] for s in inside)}); split by nearest school")
            own[k] = [s["name"] for s in inside]
    for k, gm in geoms.items():                   # closer frames: a piece with no school takes its name from the first frame
        if k in own or ref is None:
            continue
        a = gm.area
        hits = [nm for nm, rg in ref.items() if rg.intersection(gm).area > 0.6 * a]
        if len(hits) == 1:
            own[k] = hits[0]
        elif len(hits) > 1:
            own[k] = ("option", hits)
    for k, gm in geoms.items():
        if k in own:
            continue
        same = [j for j in own if pieces[j - 1][0] == pieces[k - 1][0] and isinstance(own[j], str)]
        if same:
            own[k] = own[min(same, key=lambda j: geoms[j].distance(gm))]
            continue
        nb = max((j for j in own if isinstance(own[j], str)), key=lambda j: geoms[j].buffer(0.0003).intersection(gm).length + geoms[j].buffer(0.0003).intersection(gm).area, default=None)
        if nb is not None and geoms[nb].distance(gm) < 0.001:
            own[k] = own[nb]
            ys, xs = np.nonzero(full == k)
            print(f"  piece {k} (about {gm.area * 111.3 * 111.3 * math.cos(math.radians(gm.centroid.y)):.1f} km2, pixels x {xs.min()}-{xs.max()} y {ys.min()}-{ys.max()}) has no school: joined to {own[nb]}")
        else:
            print(f"  piece {k} has no school and no neighbour: dropped")
    out = {}
    for k, nm in own.items():
        if isinstance(nm, tuple) and nm[0] == "drop":
            continue
        if isinstance(nm, tuple):                         # option area: drawn into every school it names
            for a in nm[1]:
                out.setdefault(a, []).append(geoms[k])
        elif isinstance(nm, list):                          # one drawn area, several schools: nearest-school split inside it
            from shapely.ops import voronoi_diagram
            from shapely.geometry import MultiPoint
            pts = [s for s in sch if s["name"] in nm]
            vd = voronoi_diagram(MultiPoint([(s["lon"], s["lat"]) for s in pts]), envelope=geoms[k].envelope.buffer(0.1))
            for cell in vd.geoms:
                s = next(s for s in pts if cell.contains(Point(s["lon"], s["lat"])))
                out.setdefault(s["name"], []).append(cell.intersection(geoms[k]))
        else:
            out.setdefault(nm, []).append(geoms[k])
    if os.environ.get("DEBUG_PNG") and ref is None:
        for k in sorted(own): print(f"    piece {k}: colour {pieces[k - 1][0]}: {own[k]}")
    from shapely.geometry import box
    m = 40                                            # ignore a margin: pieces cut by the frame edge are unreliable there
    xs, ys = px2ll(np.array([m, W - m]), np.array([m, H - m]))
    # a frame vouches only for what it actually drew (a closer view can come back partly blank), less a margin
    drawn = unary_union(list(geoms.values())).buffer(-m * m_per_px / 111000).buffer(0)
    return out, notes, box(min(xs), min(ys), max(xs), max(ys)).intersection(drawn), m_per_px


import os
frames = []
ref = None
for i, (png, vp) in enumerate(zip(PNGS, VIEWS)):
    o, nt, ext, mpp = trace(png, vp, ref)
    if ref is None:
        ref = {k: unary_union(v).buffer(0) for k, v in o.items()}
    frames.append((mpp, i, o, nt, ext))
out, notes, covered = {}, {}, None
for mpp, i, o, nt, ext in sorted(frames):            # sharpest first
    region = ext if covered is None else ext.difference(covered)
    for nm, v in o.items():
        g = unary_union(v).buffer(0).intersection(region)
        if not g.is_empty:
            out.setdefault(nm, []).append(g)
    notes.update(nt)
    covered = ext if covered is None else covered.union(ext)
    if len(frames) > 1:
        print(f"  frame {i + 1}: {mpp:.1f} m per pixel")
sch = province.schools(sd, level)
for lon, lat, *names in OPTIONS:                      # a fix that lands in no frame is a typo, not a no-op
    if not any(e.contains(Point(lon, lat)) for *_, e in frames):
        print(f"  WARNING: fix at {lon}, {lat} ({names}) is outside every frame")
missing = sorted(s["name"] for s in sch if s["name"] not in out)
if missing:
    print(f"  no drawn area for: {', '.join(missing)}")
fc = {"type": "FeatureCollection", "features": [
    {"type": "Feature", "properties": {"School": nm, "Note": notes.get(nm)}, "geometry": mapping(unary_union(v).buffer(0))} for nm, v in sorted(out.items())]}
Path(outp).parent.mkdir(parents=True, exist_ok=True)
json.dump(fc, open(outp, "w"))
print(f"  wrote {len(fc['features'])} catchments to {outp}")
