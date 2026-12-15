#!/usr/bin/env python3
"""Look for per-object vertex colours (RLI) in .gao records: after the GEO key + material key, find a u32 equal
to the GEO point count (or count+small) followed by that many u32 colours. Prints a summary only.
Usage: rli_probe.py UNPACKED_ROOT WOW_FILE"""
import collections, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index, parse_file
from level import gao_info
from geometry import parse_geometry
ix = Index(sys.argv[1]); data, recs, _ = parse_file(sys.argv[2])
st = collections.Counter(); rel = collections.Counter(); ex = []
for key, off, size in recs:
    g = ix.get(key) if size == 0 else data[off:off + size]
    if not g or g[:4] != b".gao": continue
    info = gao_info(ix, g)
    if not info or not info["geo"]: continue
    try: geo = parse_geometry(ix.get(info["geo"]))
    except Exception: continue
    st["gao_with_geo"] += 1
    if geo["colors"]: st["geo_has_colors"] += 1
    n = len(geo["points"])
    gp = g.find(struct.pack("<I", info["geo"]))
    hit = None
    for j in range(gp + 8, len(g) - 4, 4):
        if struct.unpack_from("<I", g, j)[0] == n and j + 4 + 4 * n <= len(g):
            hit = j; break
    if hit:
        st["rli_found"] += 1; rel[hit - gp] += 1
        if len(ex) < 3: ex.append((info["name"], n, hex(hit - gp), [hex(x) for x in struct.unpack_from("<4I", g, hit + 4)], len(g) - (hit + 4 + 4 * n)))
print(dict(st)); print("offset from geo key:", rel.most_common(6)); print(*ex, sep="\n")
