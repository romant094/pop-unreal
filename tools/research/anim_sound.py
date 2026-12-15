"""AI-function events inside animation track lists: node parameters that are sound ids of the banks.
Usage: anim_sound.py ROOT BANK_DIR"""
import collections, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
import anims
ix = Index(sys.argv[1]); ev, res, bank_of = set(), set(), {}
for root, _, files in os.walk(sys.argv[2]):
    for fn in files:
        if not fn.endswith(".sb0"): continue
        d = open(os.path.join(root, fn), "rb").read(); ver, n1, n2 = struct.unpack_from("<3I", d, 0)
        if ver not in (0xA0002, 0xA0004): continue
        for i in range(n1): v = struct.unpack_from("<I", d, 0x1c + i * 0x64)[0]; ev.add(v); bank_of[v] = fn
        for i in range(n2): v = struct.unpack_from("<I", d, 0x1c + n1 * 0x64 + i * 0x80)[0]; res.add(v); bank_of.setdefault(v, fn)
st = collections.Counter(); ntype = collections.Counter(); hit_type = collections.Counter(); ex = []; banks = collections.Counter()
for k in ix.loc:
    d = ix.get(k)
    if len(d) < 12: continue
    ntr, fl = struct.unpack_from("<HH", d, 0)
    if not 1 <= ntr <= 200 or fl > 0xff: continue
    try: trs = anims.parse_tracklist(d)
    except Exception: continue
    st["tracklists"] += 1
    for t in trs:
        for e in t["events"]:
            for par, nt, f, cat in e.get("ai", []):
                st["nodes"] += 1; ntype[nt] += 1
                u = par & 0xffffffff
                if u in ev or u in res:
                    st["sound hits"] += 1; hit_type[nt] += 1; banks[bank_of[u]] += 1
                    if len(ex) < 4: ex.append((f"{k:08x}", t["gizmo"], hex(nt), f"{u:08x}", bank_of[u], "event" if u in ev else "res"))
print(dict(st)); print("node types:", ntype.most_common(8)); print("node types of sound hits:", hit_type.most_common(5))
print("banks:", banks.most_common(8)); print("examples:", ex)
