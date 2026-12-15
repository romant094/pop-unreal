"""Count .gao whose visual is a LOD list (type 8) of GEO but gao_info finds no direct GEO.
Usage: lod_gaps.py ROOT"""
import collections, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
from level import gao_info, is_geometry
from characters import lod_keys
ix = Index(sys.argv[1]); c = collections.Counter(); ex = []
for k in ix.loc:
    d = ix.get(k)
    if d[:4] != b".gao": continue
    info = gao_info(ix, d)
    if not info: c["no info"] += 1; continue
    if info["geo"]: c["direct geo"] += 1; continue
    nl = struct.unpack_from("<I", d, 16)[0]
    for j in range(20 + nl + 74, len(d) - 3):
        v = struct.unpack_from("<I", d, j)[0]
        if v > 0x01000000 and v in ix.loc:
            lk = lod_keys(ix.get(v))
            if lk and ix.get(lk[0]) is not None and is_geometry(ix.get(lk[0])):
                c["LOD list -> GEO (missed)"] += 1; len(ex) < 4 and ex.append(info["name"]); break
    else:
        c["no visual"] += 1
print(dict(c)); print("examples:", ex)
