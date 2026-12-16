import sys, pathlib; sys.path.insert(1, str(pathlib.Path(__file__).resolve().parents[1]))  # scripts/: common, province
from common import proj
import json, numpy as np
from PIL import Image
from scipy import ndimage, signal
from shapely.geometry import shape
from shapely.ops import transform
from rasterio import features
from affine import Affine
Image.MAX_IMAGE_PIXELS = None
im = np.asarray(Image.open("big-1.png").convert("RGB")).astype(int)
H, W, _ = im.shape
dark = im.sum(2) < 520
dark[:int(H * .06)] = 0; dark[int(H * .95):] = 0; dark[:, :int(W * .01)] = 0; dark[:, int(W * .99):] = 0
LOC = "+proj=tmerc +lat_0=55.758 +lon_0=-120.235 +k=1 +x_0=0 +y_0=0 +ellps=GRS80 +units=m"
T = proj(4326, LOC)
par = [transform(T, shape(f["geometry"])).boundary for f in json.load(open("parcels.json"))["features"]]
def run(cell, angles, scales, R=5000):
    n = int(2 * R / cell)
    tf = Affine(cell, 0, -R, 0, -cell, R)
    B = features.rasterize([(g, 1) for g in par], out_shape=(n, n), transform=tf, all_touched=True).astype(np.float32)
    B = ndimage.binary_dilation(B, iterations=1).astype(np.float32)
    best = None
    for a in angles:
        for s in scales:
            # PDF mask in a north-up local grid at `cell` m: image (u,v) -> (x,y) = R(a) (s u, -s v)
            k = s / cell                             # image px -> grid cells
            m = int(max(H, W) * k * 1.5) + 4
            ca, sa = np.cos(a), np.sin(a)
            # output grid (r,c) -> image (v,u): x = c*cell, y = -r*cell (origin centre of output); invert rotation
            M = np.array([[ca, -sa], [sa, ca]])      # maps (s*u, -s*v) to (x, y)
            Minv = np.linalg.inv(M)
            # out (r,c) -> local (x,y) = (c - m/2, -(r - m/2))*cell -> (su, -sv) = Minv (x,y) -> u = .., v = ..
            A = np.zeros((2, 2)); off = np.zeros(2)
            # v = -(Minv[1,0] x + Minv[1,1] y)/s ; u = (Minv[0,0] x + Minv[0,1] y)/s ; x = (c - m/2) cell, y = -(r - m/2) cell
            A[0, 0] = Minv[1, 1] * cell / s; A[0, 1] = -Minv[1, 0] * cell / s   # v from (r, c)
            A[1, 0] = -Minv[0, 1] * cell / s; A[1, 1] = Minv[0, 0] * cell / s   # u from (r, c)
            off[0] = -(A[0, 0] + A[0, 1]) * m / 2 + H / 2; off[1] = -(A[1, 0] + A[1, 1]) * m / 2 + W / 2
            P = ndimage.affine_transform(dark.astype(np.float32), A, offset=off, output_shape=(m, m), order=1) > 0.15
            P = P.astype(np.float32)
            C = signal.fftconvolve(B, P[::-1, ::-1], mode="same")
            i = np.unravel_index(np.argmax(C), C.shape)
            sc = C[i] / P.sum()
            if best is None or sc > best[0]:
                # peak at (r,c): PDF image centre (H/2, W/2) maps to local point at grid (r,c)
                best = (sc, a, s, -R + (i[1] + .5) * cell, R - (i[0] + .5) * cell, C, i)
            print(f"  a={np.degrees(a):+.2f} s={s:.4f}  fit={sc:.3f}", flush=True) if cell > 6 else None
    sc, a, s, xc, yc, C, i = best
    # sharpness: best peak vs best value outside 60 m
    rr = int(60 / cell); C2 = C.copy(); C2[max(0, i[0] - rr):i[0] + rr, max(0, i[1] - rr):i[1] + rr] = 0
    print(f"cell {cell}: best a={np.degrees(a):.2f} s={s:.4f} centre=({xc:.0f},{yc:.0f}) fit={sc:.3f}  runner-up {C2.max() / C[i]:.2f} of peak")
    return a, s, xc, yc
s0 = 2.027 / 2
a, s, xc, yc = run(8.0, np.radians(np.arange(-3, 3.01, 1.0)), s0 * np.linspace(0.92, 1.12, 11))
a, s, xc, yc = run(3.0, a + np.radians(np.arange(-0.8, 0.81, 0.2)), s * np.linspace(0.985, 1.015, 7))
a, s, xc, yc = run(1.5, a + np.radians(np.arange(-0.15, 0.16, 0.05)), s * np.linspace(0.995, 1.005, 5))
json.dump({"a": a, "s": s, "xc": xc, "yc": yc, "W": W, "H": H, "proj": LOC}, open("georef3.json", "w"))
