"""For .gao records whose name matches PATTERN: list referenced keys (u32 that are known keys)
with offset, referenced record size and first u32. Also count gao names by pattern.
Usage: gao_refs.py ROOT PATTERN [--limit N]"""
import os, re, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index

ix = Index(sys.argv[1]); pat = re.compile(sys.argv[2], re.I)
lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 5
hits = []
for k in ix.loc:
    d = ix.get(k)
    if d[:4] != b".gao":
        continue
    nl = struct.unpack_from("<I", d, 16)[0]
    name = d[20:20 + nl].split(b"\0")[0].decode("latin-1")
    if pat.search(name):
        hits.append((name, k, d))
print(f"{len(hits)} gao match")
for name, k, d in sorted(hits)[:lim]:
    nl = struct.unpack_from("<I", d, 16)[0]
    flags = struct.unpack_from("<4I", d, 4)
    refs = []
    for j in range(20 + nl, len(d) - 3):
        v = struct.unpack_from("<I", d, j)[0]
        if v > 0x01000000 and v in ix.loc and v != k:
            r = ix.get(v)
            tag = r[:4].decode("latin-1") if r[:4] == b".gao" else "%x" % struct.unpack_from("<I", r)[0]
            refs.append(f"+{j}:{v:08x}({len(r)}b,{tag})")
    print(f"{name} {k:08x} len={len(d)} hdr={[hex(x) for x in flags]}")
    print("   ", len(refs), "refs:", " ".join(refs[:30]))
