"""Sound keys (0xF0 + Dare id) in AI instance vars (per object) and model vars (.ova) - object -> sounds map size.
Usage: ai_var_sounds.py ROOT BANKS"""
import collections, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
import ai_dump as A
ix = Index(sys.argv[1]); ids = set()
for root, _, files in os.walk(sys.argv[2]):
    for fn in files:
        if not fn.endswith(".sb0"): continue
        d = open(os.path.join(root, fn), "rb").read(); ver, n1, n2 = struct.unpack_from("<3I", d, 0)
        if ver not in (0xA0002, 0xA0004): continue
        ids |= {struct.unpack_from("<I", d, 0x1c + i * 0x64)[0] for i in range(n1)}
        ids |= {struct.unpack_from("<I", d, 0x1c + n1 * 0x64 + i * 0x80)[0] for i in range(n2)}
mods = A.models(ix)
def sounds_in(d):
    out = set()
    for j in range(0, len(d) - 3):
        v = struct.unpack_from("<I", d, j)[0]
        if v >> 24 == 0xF0 and (v & 0xFFFFFF) in ids: out.add(v & 0xFFFFFF)
    return out
inst = {k: struct.unpack("<II", ix.get(k)) for k in ix.loc if len(ix.get(k)) == 8 and struct.unpack_from("<I", ix.get(k))[0] in mods}
iv = {k: sounds_in(ix.get(v)) for k, (m, v) in inst.items() if v in ix.loc}
mv = {m: set().union(*[sounds_in(ix.get(key)) for key, t in p if t in (".ova",) and key in ix.loc] or [set()]) for m, p in mods.items()}
fn = {m: set().union(*[sounds_in(ix.get(key)) for key, t in p if t == ".ofc" and key in ix.loc] or [set()]) for m, p in mods.items()}
print(f"instances {len(inst)}, with sounds in their vars {sum(1 for s in iv.values() if s)}; distinct ids {len(set().union(*iv.values()))}")
print(f"models with sounds in .ova {sum(1 for s in mv.values() if s)} ({len(set().union(*mv.values()))} ids); in function bytes {sum(1 for s in fn.values() if s)} ({len(set().union(*fn.values()))} ids)")
allc = set().union(*iv.values(), *mv.values(), *fn.values()); print(f"total Dare ids reachable from AI data: {len(allc)} of {len(ids)}")
