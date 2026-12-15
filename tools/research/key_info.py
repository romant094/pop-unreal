"""Describe keys: size, first N bytes hex (<=64), and referenced known keys (any byte offset).
Usage: key_info.py ROOT KEY [KEY...] [--bytes 48]"""
import os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
args = [a for a in sys.argv[2:] if not a.startswith("--")]
nb = min(64, int(sys.argv[sys.argv.index("--bytes") + 1])) if "--bytes" in sys.argv else 48
if "--bytes" in sys.argv: args.remove(str(nb)) if str(nb) in args else None
ix = Index(sys.argv[1])
for a in args:
    k = int(a, 16); d = ix.get(k)
    if d is None:
        print(f"{k:08x}: missing"); continue
    refs = []
    for j in range(0, len(d) - 3):
        v = struct.unpack_from("<I", d, j)[0]
        if v > 0x01000000 and v in ix.loc and v != k:
            refs.append(f"+{j}:{v:08x}")
    print(f"{k:08x}: {len(d)}b {d[:nb].hex(' ', 4)}")
    print(f"    refs({len(refs)}): {' '.join(refs[:16])}")
