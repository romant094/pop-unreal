"""Print gao names/matrices for a key-list record (u32 keys). Usage: key_list_names.py ROOT LISTKEY [--limit N]"""
import os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
from level import gao_info
ix = Index(sys.argv[1]); lk = int(sys.argv[2], 16)
lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 70
d = ix.get(lk); keys = struct.unpack_from(f"<{len(d)//4}I", d)
print(f"{len(keys)} keys")
for i, k in enumerate(keys[:lim]):
    g = ix.get(k)
    if g is None: print(i, f"{k:08x} missing"); continue
    info = gao_info(ix, g) if g[:4] == b".gao" else None
    if info:
        m = info["matrix"]
        print(f"{i:2d} {k:08x} {len(g):5d}b {info['name']:28s} T=({m[12]:.3f},{m[13]:.3f},{m[14]:.3f}) geo={info['geo'] and hex(info['geo'])}")
    else:
        print(i, f"{k:08x} {len(g)}b not gao {g[:8].hex()}")
