"""Collision coverage: worlds without collision (names, object counts), colmaps never referenced by a gao,
gao records whose ColMap candidate failed the shape check. Usage: col_gaps.py ROOT COLLISION_DIR"""
import collections, glob, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index, parse_file
from collision import find_colmaps
ix = Index(sys.argv[1]); cm = find_colmaps(ix)
done = {os.path.basename(f)[:-5] for f in glob.glob(os.path.join(sys.argv[2], "*.gltf"))}
refd = set(); nocol = []
# loose candidates: records starting with u8 n (1..64) + 3 bytes and n keys, without shape check
loose = {}
for k in ix.loc:
    d = ix.get(k); n = d[0] if d else 0
    if 1 <= n <= 64 and len(d) == 4 + 4 * n and all(c in ix.loc for c in struct.unpack_from(f"<{n}I", d, 4)):
        loose[k] = [ix.get(c)[4] if len(ix.get(c)) > 4 else -1 for c in struct.unpack_from(f"<{n}I", d, 4)]
for w in sorted(glob.glob(os.path.join(sys.argv[1], "Bin", "*_wow_*.bin"))):
    base = os.path.basename(w).split("_wow_")[0]; data, recs, _ = parse_file(w)
    ngao = sum(1 for k, o, s in recs if data[o:o + 4] == b".gao")
    for k, o, s in recs:
        if data[o:o + 4] != b".gao": continue
        g = ix.get(k) if s == 0 else data[o:o + s]
        for j in range(20, len(g) - 3):
            v = struct.unpack_from("<I", g, j)[0]
            if v in cm: refd.add(v)
    if base not in done: nocol.append((base, ngao))
print(f"colmaps {len(cm)}, referenced by a world gao {len(refd)}; loose candidates {len(loose)} "
      f"(extra vs strict: {len(set(loose) - set(cm))}, their shape bytes {collections.Counter(t for k in set(loose)-set(cm) for t in loose[k]).most_common(6)})")
nocol.sort(key=lambda x: -x[1])
print(f"worlds without collision: {len(nocol)}; biggest by gao count: {nocol[:12]}")
print("with <=5 gao:", sum(1 for _, n in nocol if n <= 5))
