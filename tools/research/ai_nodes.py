"""Node-type coverage of the AI link table over all .ofc functions, by category; flags of function nodes.
Usage: ai_nodes.py ROOT LINKS_JSON"""
import collections, json, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
ix = Index(sys.argv[1]); L = json.load(open(sys.argv[2])); links = {int(k): v for k, v in L["links"].items()}
funcs = set()
for k in ix.loc:
    d = ix.get(k)
    if len(d) < 16 or len(d) % 8: continue
    pairs = [(struct.unpack_from("<I", d, i)[0], d[i + 4:i + 8]) for i in range(0, len(d), 8)]
    if all(t[:1] == b"." and all(97 <= c <= 122 for c in t[1:]) for _, t in pairs):
        funcs.update(k2 for k2, t in pairs if t == b".ofc")
cat = collections.Counter(); known = collections.Counter(); unk = collections.Counter(); fflags = collections.Counter(); ex = collections.Counter()
for k in funcs:
    d = ix.get(k); nb = struct.unpack_from("<I", d, 4)[0]
    for i in range(nb // 8):
        par, nt, fl, cg = struct.unpack_from("<iHBB", d, 8 + 8 * i)
        cname = links.get(cg, {}).get("name", f"cat{cg}"); cat[cname] += 1
        if nt in links: known[cname] += 1; ex[(cname, links[nt]["name"])] += 1
        else: unk[(cname, nt)] += 1
        if "Function" in cname: fflags[fl] += 1
print("nodes by category (known type / total):")
for c, n in cat.most_common(10): print(f"  {c:28s} {known[c]:7d} / {n}")
print("unknown types top:", unk.most_common(8)); print("function node flags:", fflags.most_common(8))
print("most common:", [f"{a[0][12:]}:{a[1][7:]}" for a, _ in ex.most_common(12)])
