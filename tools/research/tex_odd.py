"""Header summary of given texture keys: size, u32 fields 0x00..0x3c, expected BGRA size.
Usage: tex_odd.py ROOT KEY..."""
import os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
ix = Index(sys.argv[1])
for a in sys.argv[2:]:
    k = int(a, 16); d = ix.get(k)
    f = struct.unpack_from("<16I", d, 0) if len(d) >= 64 else ()
    w, h = (struct.unpack_from("<HH", d, 0x0c) if len(d) > 0x10 else (0, 0))
    print(f"{k:08x} size={len(d)} w,h@0c={w},{h} need BGRA={w*h*4+56} fields={[hex(x) for x in f[:16]]}")
    print("   all locations:", [(os.path.basename(p), sz) for kk, (p, o, sz) in [(k, ix.loc[k])]])
