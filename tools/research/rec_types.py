"""Histogram of record types over all unique keys: printable 4-byte tag at +0, else u32 at +0.
Usage: rec_types.py UNPACKED_ROOT [--limit 40]"""
import collections, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index

ix = Index(sys.argv[1])
lim = int(sys.argv[3]) if len(sys.argv) > 3 else 40
h = collections.Counter(); sz = collections.defaultdict(int); ex = {}
for k in ix.loc:
    d = ix.get(k)
    t = d[:4]
    tag = t.decode("latin-1") if all(32 <= c < 127 for c in t) else "u32:%08x" % struct.unpack("<I", t)[0] if len(t) == 4 else "short"
    if tag.startswith("u32:") and struct.unpack("<I", t)[0] > 64:
        tag = "u32:other"
    h[tag] += 1; sz[tag] += len(d); ex.setdefault(tag, f"{k:08x}")
print(f"unique keys {len(ix.loc)}")
for tag, n in h.most_common(lim):
    print(f"{tag:14s} {n:6d}  {sz[tag]/1e6:8.1f} MB  e.g. {ex[tag]}")
