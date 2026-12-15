"""Compare GEO skin bone matrices with the skeleton's composed bone matrices.
Usage: skin_probe.py ROOT SKELLIST GEOKEY"""
import os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
from level import gao_info
from geometry import parse_geometry

def m4(m15):  # Jade row-vector matrix (rows I,J,K,T with padding) -> 4x4 row-major
    return [list(m15[0:3]) + [0], list(m15[4:7]) + [0], list(m15[8:11]) + [0], list(m15[12:15]) + [1]]
def mul(a, b): return [[sum(a[i][k] * b[k][j] for k in range(4)) for j in range(4)] for i in range(4)]
def inv_affine(m):
    r = [[m[j][i] for j in range(3)] for i in range(3)]  # transpose 3x3 (assumes orthonormal)
    t = m[3][:3]; nt = [-sum(t[k] * r[k][j] for k in range(3)) for j in range(3)]
    return [r[0] + [0], r[1] + [0], r[2] + [0], nt + [1]]
def diff(a, b): return max(abs(a[i][j] - b[i][j]) for i in range(4) for j in range(4))

ix = Index(sys.argv[1]); sk = int(sys.argv[2], 16); gk = int(sys.argv[3], 16)
pal_gao = int(sys.argv[4], 16) if len(sys.argv) > 4 else None
d = ix.get(sk); keys = list(struct.unpack_from(f"<{len(d)//4}I", d)); kset = set(keys)
local, parent, names = [], [], []
for k in keys:
    g = ix.get(k); info = gao_info(ix, g); names.append(info["name"]); local.append(m4(info["matrix"]))
    nl = struct.unpack_from("<I", g, 16)[0]; p = -1
    for j in range(20 + nl + 74, len(g) - 3):
        v = struct.unpack_from("<I", g, j)[0]
        if v in kset and v != k: p = keys.index(v); break
    parent.append(p)
world = [None] * len(keys)
def w(i):
    if world[i] is None: world[i] = local[i] if parent[i] < 0 else mul(local[i], w(parent[i]))
    return world[i]
for i in range(len(keys)): w(i)
print("roots:", [names[i] for i in range(len(keys)) if parent[i] < 0][:5], " parents ok:", sum(p >= 0 for p in parent))
geo = parse_geometry(ix.get(gk)); skin = geo["skin"]
print(f"geo {gk:08x}: {len(geo['points'])} pts, {len(skin)} bone blocks, bone ids {sorted(b['bone'] for b in skin)[:40]}")
pal = None
if pal_gao:
    g = ix.get(pal_gao)
    for j in range(20, len(g) - 12):  # count followed by (key in skeleton, u32) pairs
        n = struct.unpack_from("<I", g, j)[0]
        if 0 < n < 256 and struct.unpack_from("<I", g, j + 4)[0] in kset:
            pal = [keys.index(struct.unpack_from("<I", g, j + 4 + 8 * q)[0]) for q in range(n)]
            print(f"palette at +{j}: n={n}, second u32s={[struct.unpack_from('<I', g, j + 8 + 8*q)[0] for q in range(min(n, 8))]}")
            break
stats = []
for b in skin:
    M = [b["matrix"][r*4:r*4+4] for r in range(4)]
    i = pal[b["bone"]] if pal else b["bone"]
    stats.append((diff(M, w(i)), diff(M, inv_affine(w(i)))))
print("all blocks: max |M-W| %.4f  max |M-W^-1| %.4f" % (max(a for a, _ in stats), max(b for _, b in stats)))
for b in skin[:4]:
    M = [b["matrix"][r*4:r*4+4] for r in range(4)]
    i = pal[b["bone"]] if pal else b["bone"]
    if i >= len(keys): print("bone", i, "out of range"); continue
    print(f"bone {i:2d} {names[i][:24]:24s} n={len(b['weights'])} |M-W|={diff(M, w(i)):.4f} |M-W^-1|={diff(M, inv_affine(w(i))):.4f}  M.T={[round(x,3) for x in M[3][:3]]} W.T={[round(x,3) for x in w(i)[3][:3]]}")
ws = [x for b in skin for x in b["weights"]]
print("weights sample:", ws[:4])

# vertex test: points with weight ~1 transformed by M (row-vector) should be near the bone if M = inverse bind
pts = geo["points"]
def xf(p, M): return [p[0]*M[0][j] + p[1]*M[1][j] + p[2]*M[2][j] + M[3][j] for j in range(3)]
def mag(v): return sum(c*c for c in v) ** 0.5
res = {"p*M": [], "p*M^T": [], "p*inv(M)": [], "p*W^-1": []}
for b in skin:
    M = [b["matrix"][r*4:r*4+4] for r in range(4)]
    MT = [[M[j][i] for j in range(4)] for i in range(4)]
    i = pal[b["bone"]] if pal else b["bone"]
    for v, wt in b["weights"]:
        if wt > 0.99:
            p = pts[v]
            res["p*M"].append(mag(xf(p, M)))
            res["p*M^T"].append(mag([sum(p[k]*MT[k][j] for k in range(3)) + MT[3][j] for j in range(3)]))
            res["p*inv(M)"].append(mag(xf(p, inv_affine(M))))
            res["p*W^-1"].append(mag(xf(p, inv_affine(w(i)))))
for k, v in res.items():
    v.sort(); print(f"{k:10s} median dist {v[len(v)//2]:.3f}  p90 {v[int(len(v)*.9)]:.3f}  (n={len(v)})")
b = skin[0]; print("M rows:", [[round(x, 3) for x in b['matrix'][r*4:r*4+4]] for r in range(4)])
print("pts bbox:", [round(min(p[i] for p in pts), 2) for i in range(3)], [round(max(p[i] for p in pts), 2) for i in range(3)])

# D_i = M_i * W_i maps mesh space -> skeleton space; constant D means skeleton pose == bind pose
Ds = []
for b in skin:
    M = [b["matrix"][r*4:r*4+4] for r in range(4)]
    i = pal[b["bone"]] if pal else b["bone"]
    Ds.append((names[i], mul(M, w(i))))
ref = Ds[0][1]
spread = sorted(((diff(D, ref), n) for n, D in Ds), reverse=True)
print("D ref (bone %s):" % Ds[0][0], [[round(x, 3) for x in r] for r in ref])
print("D spread max: %.4f; worst bones: %s" % (spread[0][0], [(n[9:24], round(e, 3)) for e, n in spread[:5]]))
print("D spread median: %.4f" % spread[len(spread)//2][0])
