"""GEO records of one world: size of the data after the triangles (PC tail) vs vertex counts; search the tail for
a run of float pairs in [0,1] of length ~num vertices/uvs (second UV set). Usage: geo_tail.py ROOT WOW_PREFIX"""
import collections, glob, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index, parse_file
from geometry import parse_geometry, GeoError
from level import gao_info
ix = Index(sys.argv[1]); w = glob.glob(os.path.join(sys.argv[1], "Bin", sys.argv[2] + "_wow_*.bin"))[0]
data, recs, _ = parse_file(w); st = collections.Counter(); ex = []
for k, o, s in recs:
    if data[o:o + 4] != b".gao": continue
    info = gao_info(ix, ix.get(k) if s == 0 else data[o:o + s])
    if not info or not info["geo"]: continue
    d = ix.get(info["geo"])
    try: g = parse_geometry(d)
    except GeoError: continue
    end = g.get("end")
    if end is None: st["no end offset"] += 1; continue
    tail = len(d) - end; st["geos"] += 1; st["tail>0"] += tail > 0
    nv = len(g["points"]); nu = len(g["uvs"])
    best = 0
    for al in range(end, min(end + 64, len(d) - 8)):
        run, p = 0, al
        while p + 8 <= len(d):
            u, v = struct.unpack_from("<2f", d, p)
            if 0 <= u <= 1 and 0 <= v <= 1: run += 1; p += 8
            else: break
        best = max(best, run)
    if len(ex) < 6: ex.append((f"{info['geo']:08x}", nv, nu, tail, best))
    st["uv2-like run >= verts"] += best >= nv * 0.9
print(dict(st)); print("examples (geo, verts, uvs, tail bytes, longest [0,1] pair run):", ex)
