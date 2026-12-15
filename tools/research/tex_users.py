"""Who uses given textures: materials containing the key, then gao/GEO names using those materials.
Usage: tex_users.py ROOT FORMAT_NAME (from extracted/textures/_textures.json) [--limit N]"""
import collections, json, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
ix = Index(sys.argv[1]); lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 10
man = json.load(open("extracted/textures/_textures.json")); man = man if isinstance(man, list) else man.get("textures", man)
keys = {int(e["key"], 16): e for e in man if e["format_name"] == sys.argv[2]}
users = collections.defaultdict(set)
kb = {struct.pack("<I", k): k for k in keys}
for k in ix.loc:
    d = ix.get(k)
    if d[:4] in (b".gao",) or k in keys: continue
    for b, tk in kb.items():
        if b in d: users[tk].add(k)
mat_users = collections.defaultdict(list)
mats = {m for s in users.values() for m in s}; mb = {struct.pack("<I", m): m for m in mats}
for k in ix.loc:
    d = ix.get(k)
    if d[:4] != b".gao": continue
    nl = struct.unpack_from("<I", d, 16)[0]; name = d[20:20 + nl].split(b"\0")[0].decode("latin-1")
    for b, m in mb.items():
        if b in d: mat_users[m].append(name)
nouse = [f"{k:08x}" for k in keys if not users[k]]
print(f"{len(keys)} textures of {sys.argv[2]}; referenced by some record: {len(keys) - len(nouse)}; unreferenced e.g. {nouse[:4]}")
rows = []
for tk, e in keys.items():
    names = sorted({n for m in users[tk] for n in mat_users[m]})
    rows.append((e["key"], f"{e['width']}x{e['height']}", len(users[tk]), names[:3]))
for r in rows[:lim]: print(" ", r)
