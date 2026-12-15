"""AI functions (.ofc): header (local stack size, node buffer, string buffer) totals, name samples.
Usage: ai_functions.py ROOT"""
import collections, os, re, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
ix = Index(sys.argv[1]); funcs = set(); models = collections.Counter()
for k in ix.loc:
    d = ix.get(k)
    if len(d) < 16 or len(d) % 8: continue
    pairs = [(struct.unpack_from("<I", d, i)[0], d[i + 4:i + 8]) for i in range(0, len(d), 8)]
    if all(t[:1] == b"." and all(97 <= c <= 122 for c in t[1:]) for _, t in pairs):
        for key, t in pairs:
            if t == b".ofc": funcs.add(key)
st = collections.Counter(); names = collections.Counter(); nodes = []; ok = 0
for k in funcs:
    d = ix.get(k)
    if d is None or len(d) < 12: continue
    stack, nb = struct.unpack_from("<iI", d, 0)
    if 8 + nb + 4 > len(d): st["bad header"] += 1; continue
    sb = struct.unpack_from("<I", d, 8 + nb)[0]
    if 12 + nb + sb != len(d): st["size mismatch"] += 1
    else: ok += 1
    nodes.append(nb // 8)
    s = d[12 + nb:12 + nb + sb]
    if sb: st["with strings"] += 1
    for m in re.findall(rb"\b(?:fn_|Proc_|proc_)[A-Za-z0-9_]{3,}", s): names[m.decode()] += 1
print(f"functions {len(funcs)}, header layout matches (stack, nodes, strings) exactly: {ok}; {dict(st)}")
nodes.sort(); print(f"nodes total {sum(nodes)}, median {nodes[len(nodes)//2]}, max {nodes[-1]}")
print(f"distinct fn_/Proc_ names in string buffers: {len(names)}; examples: {[n for n, _ in names.most_common(8)]}")
