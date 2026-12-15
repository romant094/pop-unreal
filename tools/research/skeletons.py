"""Find skeleton lists (records = u32 list of .gao keys, >= 5 bones, referenced by an 8-byte pointer record)
and skinned mesh gaos (visual GEO with skin + palette). Report coverage.
Usage: skeletons.py ROOT [--limit N]"""
import collections, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
ix = Index(sys.argv[1]); lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 15
gao = {}; skin_geo = set()
for k in ix.loc:
    d = ix.get(k)
    if d[:4] == b".gao":
        nl = struct.unpack_from("<I", d, 16)[0]; gao[k] = (d[20:20 + nl].split(b"\0")[0].decode("latin-1"), d, 20 + nl)
    elif len(d) > 0x2c and d[:8] == b"\x01\0\0\0\x07\0\0\0" and struct.unpack_from("<I", d, 0x24)[0] == 0xC0DE2002:
        skin_geo.add(k)
lists = {}
for k in ix.loc:
    d = ix.get(k)
    if len(d) >= 20 and len(d) % 4 == 0:
        ks = struct.unpack_from(f"<{len(d)//4}I", d)
        if all(x in gao for x in ks): lists[k] = ks
ptr = {}
for k in ix.loc:
    d = ix.get(k)
    if len(d) == 8:
        a, b = struct.unpack("<II", d)
        if a in lists and b == 0: ptr[a] = k
skels = {k: v for k, v in lists.items() if k in ptr}
print(f"gao {len(gao)}, skinned GEO {len(skin_geo)}, gao-lists {len(lists)}, skeleton lists (with ptr) {len(skels)}")
# skinned mesh gaos: geo ref + palette (n, then n x (key, i))
meshes = []
for k, (name, d, e) in gao.items():
    g = None
    for j in range(e, len(d) - 3):
        v = struct.unpack_from("<I", d, j)[0]
        if v in skin_geo: g = (j, v); break
        if v > 0x01000000 and v in ix.loc:
            r = ix.get(v)
            if len(r) >= 19 and r[:4] == b"\x08\0\0\0":  # LOD list: keys from +15
                n = r[8]; lods = [struct.unpack_from("<I", r, 15 + 4*q)[0] for q in range(n) if 19 + 4*q <= len(r)]
                if lods and lods[0] in skin_geo: g = (j, lods[0]); break
    if not g: continue
    pal = None
    for j in range(g[0] + 8, len(d) - 12):
        n = struct.unpack_from("<I", d, j)[0]
        if 0 < n < 256 and j + 4 + 8 * n <= len(d) and all(struct.unpack_from("<I", d, j + 4 + 8*q)[0] in gao for q in range(n)):
            pal = [struct.unpack_from("<I", d, j + 4 + 8*q)[0] for q in range(n)]; break
    meshes.append((name, k, g[1], pal))
print(f"skinned mesh gaos {len(meshes)}, with palette {sum(1 for m in meshes if m[3])}")
cover = collections.Counter(); owner = {}
for name, k, gk, pal in meshes:
    if not pal: continue
    ps = set(pal); hit = [s for s, ks in skels.items() if ps <= set(ks)]
    cover[len(hit) > 0] += 1
    for s in hit: owner.setdefault(s, []).append(name)
print("palette inside a skeleton:", dict(cover))
rows = sorted(skels.items(), key=lambda kv: -len(owner.get(kv[0], [])))
for s, ks in rows[:lim]:
    print(f"skel {s:08x} bones={len(ks):3d} root={gao[ks[0]][0][:26]:26s} meshes={len(owner.get(s, [])):3d} e.g. {sorted(set(owner.get(s, [])))[:2]}")
nop = [m for m in meshes if not m[3]]
import random; random.seed(1)
print("no-palette examples:", [m[0] for m in random.sample(nop, 8)])
mm = sorted(m[0] for m in nop if m[0].startswith(("M_", "B_")))
print("no-palette M_/B_:", len(mm), mm[:15])
print("with palette:", sorted(m[0] for m in meshes if m[3])[:50])
