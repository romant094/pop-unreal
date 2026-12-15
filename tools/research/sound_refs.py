"""Find Jade records that contain sound ids (bank section1 event ids / section2 resource ids) as u32 at any
alignment. Summary by record kind + examples. Needs numpy: uv run --with numpy python3 sound_refs.py ROOT BANKS"""
import collections, os, struct, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
ix = Index(sys.argv[1])
ev, res = set(), set(); bank_of = {}
for root, _, files in os.walk(sys.argv[2]):
    for fn in files:
        if not fn.endswith(".sb0"): continue
        d = open(os.path.join(root, fn), "rb").read()
        ver, n1, n2, n3, nx = struct.unpack_from("<5I", d, 0)
        if ver not in (0xA0002, 0xA0004): continue
        for i in range(n1): v = struct.unpack_from("<I", d, 0x1c + i * 0x64)[0]; ev.add(v); bank_of[v] = fn
        s2 = 0x1c + n1 * 0x64
        for i in range(n2): v = struct.unpack_from("<I", d, s2 + i * 0x80)[0]; res.add(v); bank_of.setdefault(v, fn)
allids = np.array(sorted(ev | res), dtype=np.uint32)
print(f"ids: events {len(ev)}, resources {len(res)}, high u16 values {len({x >> 16 for x in ev | res})}")
kinds = collections.Counter(); hits_ev = collections.Counter(); ex = collections.defaultdict(list); found = set()
for k in ix.loc:
    d = ix.get(k)
    if len(d) < 4: continue
    kind = ".gao" if d[:4] == b".gao" else "t%x" % struct.unpack_from("<I", d)[0] if struct.unpack_from("<I", d)[0] < 64 else "other"
    a = np.frombuffer(d, dtype=np.uint8)
    hit = []
    for al in range(4):
        n = (len(d) - al) // 4
        if n <= 0: continue
        v = a[al:al + 4 * n].view("<u4")
        m = np.isin(v, allids)
        if m.any(): hit += [int(x) for x in v[m]]
    if hit:
        kinds[kind] += 1; found.update(hit)
        for h in hit: hits_ev["event" if h in ev else "resource"] += 1
        if len(ex[kind]) < 3: ex[kind].append((f"{k:08x}", len(d), [f"{h:08x}:{bank_of[h]}" for h in hit[:3]]))
print("records with sound ids by kind:", kinds.most_common(10))
print("hits:", dict(hits_ev), "distinct ids referenced:", len(found), "of", len(allids))
for kd, e in list(ex.items())[:6]: print(kd, e)
