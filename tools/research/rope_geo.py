"""Skinned GEO that fail to parse: try body offsets after the skin block (0..256) and report which parse with
plausible data (all triangle indices in range). Usage: rope_geo.py ROOT"""
import collections, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
from geometry import parse_geometry, _parse_body, GeoError, SKIN_MARK
ix = Index(sys.argv[1]); fails = []; found = collections.Counter(); ex = []
for k in ix.loc:
    d = ix.get(k)
    if len(d) > 0x2c and d[:8] == b"\x01\0\0\0\x07\0\0\0" and struct.unpack_from("<I", d, 0x24)[0] == SKIN_MARK:
        try: parse_geometry(d)
        except GeoError: fails.append(k)
print("failing skinned GEO:", len(fails))
for k in fails:
    d = ix.get(k); h = struct.unpack_from("<11I", d, 0); o = 44
    for _ in range(h[10] >> 16):
        bone, n = struct.unpack_from("<HH", d, o); o += 72 + n * 4
    ok = []
    for extra in range(0, 260, 4):
        try:
            g = _parse_body(d, o + extra, h)
            if g["elements"] and all(t[0] < len(g["points"]) for e in g["elements"] for t in e["triangles"]): ok.append(extra)
        except (GeoError, struct.error): pass
    found[tuple(ok[:2])] += 1
    if len(ex) < 4: ex.append((f"{k:08x}", h[10] >> 16, h[10] & 0xffff, ok[:3], d[o:o + 16].hex(" ", 4)))
print("working extra offsets:", found.most_common(5)); print("examples (key, bones, low16, extras, bytes after skin):", ex)

# variants of the skin block layout
def try_variant(d, wsize, hdr):
    h = struct.unpack_from("<11I", d, 0); o = 44
    for _ in range(h[10] >> 16):
        bone, n = struct.unpack_from("<HH", d, o); o += hdr + n * wsize
    for extra in (0, 4, 8):
        try:
            g = _parse_body(d, o + extra, h)
            if g["elements"] and all(t[0] < len(g["points"]) for e in g["elements"] for t in e["triangles"]): return extra
        except (GeoError, struct.error): pass
    return None
for wsize, hdr in ((4, 72), (8, 72), (6, 72), (4, 76), (4, 68), (8, 68)):
    r = [try_variant(ix.get(k), wsize, hdr) for k in fails]
    print(f"weight {wsize} B, block header {hdr} B: parsed {sum(x is not None for x in r)}/{len(fails)}")
