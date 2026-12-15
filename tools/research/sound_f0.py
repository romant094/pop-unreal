"""Count 0xF0xxxxxx keys in all Jade records (numpy, any alignment) and how many match bank ids (low 24 bits).
Usage: uv run --with numpy python3 sound_f0.py ROOT BANKS"""
import collections, os, struct, sys
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
ix = Index(sys.argv[1]); ev, res = set(), set()
for root, _, files in os.walk(sys.argv[2]):
    for fn in files:
        if not fn.endswith(".sb0"): continue
        d = open(os.path.join(root, fn), "rb").read(); ver, n1, n2 = struct.unpack_from("<3I", d, 0)
        if ver not in (0xA0002, 0xA0004): continue
        ev |= {struct.unpack_from("<I", d, 0x1c + i * 0x64)[0] for i in range(n1)}
        res |= {struct.unpack_from("<I", d, 0x1c + n1 * 0x64 + i * 0x80)[0] for i in range(n2)}
found = collections.Counter(); kinds = collections.Counter()
for k in ix.loc:
    d = ix.get(k); a = np.frombuffer(d, dtype=np.uint8); hits = set()
    for al in range(4):
        n = (len(d) - al) // 4
        if n <= 0: continue
        v = a[al:al + 4 * n].view("<u4"); m = (v >> 24) == 0xF0
        hits |= {int(x) for x in v[m]}
    for h in hits:
        low = h & 0xFFFFFF; found[h] += 1
        kinds["event" if low in ev else "resource" if low in res else "no match"] += 1
print(f"distinct F0 keys {len(found)}; matches by distinct key: "
      f"event {sum(1 for h in found if h & 0xFFFFFF in ev)}, resource {sum(1 for h in found if (h & 0xFFFFFF) in res and (h & 0xFFFFFF) not in ev)}, "
      f"none {sum(1 for h in found if (h & 0xFFFFFF) not in ev | res)}; record hits {dict(kinds)}")
print("bank ids covered: events", len({h & 0xFFFFFF for h in found} & ev), "of", len(ev), "; resources", len({h & 0xFFFFFF for h in found} & res), "of", len(res))
