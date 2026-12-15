"""AI data survey: models (key/tag pairs), instances (model+vars), referenced function/var records,
trigger/waypoint-like objects. Usage: ai_stats.py ROOT"""
import collections, os, re, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
ix = Index(sys.argv[1])
models = {}; tags = collections.Counter(); tag_present = collections.Counter(); tag_size = collections.defaultdict(list)
for k in ix.loc:
    d = ix.get(k)
    if len(d) < 16 or len(d) % 8: continue
    pairs = [(struct.unpack_from("<I", d, i)[0], d[i + 4:i + 8]) for i in range(0, len(d), 8)]
    if all(t[:1] == b"." and all(97 <= c <= 122 for c in t[1:]) for _, t in pairs):
        models[k] = pairs
        for key, t in pairs:
            tg = t.decode(); tags[tg] += 1
            if key in ix.loc: tag_present[tg] += 1; tag_size[tg].append(len(ix.get(key)))
inst = [k for k in ix.loc if len(ix.get(k)) == 8 and struct.unpack_from("<I", ix.get(k))[0] in models]
print(f"AI models {len(models)}, instances {len(inst)}, model entries {sum(tags.values())}")
for tg, n in tags.most_common(12):
    sz = sorted(tag_size[tg]); med = sz[len(sz)//2] if sz else 0
    print(f"  {tg}: {n} refs, record present for {tag_present[tg]} (median size {med} b, total {sum(sz)/1e6:.1f} MB)")
names = collections.Counter(); ex = collections.defaultdict(list)
pat = {"trigger": r"trig|zde|zdm|detect", "waypoint/net": r"way|wp_|_wp|net|path", "camera": r"cam", "door/lever": r"door|porte|lever|levier|switch", "enemy spawn": r"spawn|gen_|generat"}
for k in ix.loc:
    d = ix.get(k)
    if d[:4] != b".gao": continue
    nl = struct.unpack_from("<I", d, 16)[0]; n = d[20:20 + nl].split(b"\0")[0].decode("latin-1").lower()
    for cat, rx in pat.items():
        if re.search(rx, n): names[cat] += 1; len(ex[cat]) < 3 and ex[cat].append(n); break
print("gao by name category:", dict(names)); print("examples:", dict(ex))
