"""List GEO records with a skin block (marker 0xC0DE2002 at +0x24) and gao that reference them.
Usage: skinned_geos.py ROOT [PATTERN] [--limit N]"""
import collections, os, re, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
ix = Index(sys.argv[1])
pat = re.compile(sys.argv[2], re.I) if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else None
lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 20
skinned = {}
for k in ix.loc:
    d = ix.get(k)
    if len(d) > 0x2c and d[:8] == b"\x01\0\0\0\x07\0\0\0" and struct.unpack_from("<I", d, 0x24)[0] == 0xC0DE2002:
        skinned[k] = (struct.unpack_from("<I", d, 0x10)[0], struct.unpack_from("<I", d, 0x28)[0] >> 16)
users = collections.defaultdict(list)
for k in ix.loc:
    d = ix.get(k)
    if d[:4] != b".gao": continue
    nl = struct.unpack_from("<I", d, 16)[0]; name = d[20:20 + nl].split(b"\0")[0].decode("latin-1")
    for j in range(20 + nl, len(d) - 3):
        v = struct.unpack_from("<I", d, j)[0]
        if v in skinned: users[v].append(name)
print(f"skinned GEO: {len(skinned)}; referenced by a gao: {sum(1 for k in skinned if users[k])}")
rows = [(k, *skinned[k], users[k]) for k in skinned if not pat or any(pat.search(n) for n in users[k])]
for k, npts, nb, us in sorted(rows, key=lambda r: -r[1])[:lim]:
    print(f"{k:08x} pts={npts:5d} bones={nb:3d} users={len(us)} {sorted(set(us))[:3]}")
