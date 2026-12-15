"""For a record read as u32 list: histogram of entries (key -> target size bucket + first u32), non-key values.
Usage: list_targets.py ROOT KEY [--limit N]"""
import collections, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
ix = Index(sys.argv[1]); d = ix.get(int(sys.argv[2], 16))
lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 12
vals = struct.unpack_from(f"<{len(d)//4}I", d)
h = collections.Counter(); ex = {}; nonkey = collections.Counter()
for v in vals:
    if v > 0x01000000 and v in ix.loc:
        r = ix.get(v); t = "gao" if r[:4] == b".gao" else "%x" % struct.unpack_from("<I", r)[0] if len(r) >= 4 else "tiny"
        b = 8 if len(r) == 8 else 10 ** len(str(len(r)))
        h[(t, b)] += 1; ex.setdefault((t, b), f"{v:08x}({len(r)}b)")
    else:
        nonkey[v if v < 0x10000 else "big"] += 1
print(f"{len(vals)} u32: keys {sum(h.values())}; non-key {sum(nonkey.values())} top {nonkey.most_common(6)}")
for (t, b), n in h.most_common(lim): print(f"  first={t:10s} size<{b:<8d} n={n:4d} e.g. {ex[(t, b)]}")
print("head:", " ".join(f"{v:08x}" for v in vals[:12]))
