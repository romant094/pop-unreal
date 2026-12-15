"""Jade sound banks: records = u32 count + count x u32 0xF0xxxxxx keys (or plain list) whose low 24 bits are Dare
ids; which gao reference them. Usage: snd_banks.py ROOT BANKS"""
import collections, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
ix = Index(sys.argv[1]); ids = set(); bank_of = {}
for root, _, files in os.walk(sys.argv[2]):
    for fn in files:
        if not fn.endswith(".sb0"): continue
        d = open(os.path.join(root, fn), "rb").read(); ver, n1, n2 = struct.unpack_from("<3I", d, 0)
        if ver not in (0xA0002, 0xA0004): continue
        for i in range(n1): v = struct.unpack_from("<I", d, 0x1c + i * 0x64)[0]; ids.add(v); bank_of[v] = fn
        for i in range(n2): v = struct.unpack_from("<I", d, 0x1c + n1 * 0x64 + i * 0x80)[0]; ids.add(v); bank_of.setdefault(v, fn)
banks = {}; layout = collections.Counter()
for k in ix.loc:
    d = ix.get(k)
    if len(d) < 8 or len(d) % 4: continue
    v = struct.unpack_from(f"<{len(d)//4}I", d)
    for skip, name in ((1, "count+keys"), (0, "keys")):
        body = v[skip:]
        if skip and v[0] != len(body) and v[0] * 2 != len(body): continue
        f0 = [x for x in body if x >> 24 == 0xF0]
        if len(f0) >= 2 and sum((x & 0xFFFFFF) in ids for x in f0) >= 0.8 * len(f0) and len(f0) >= 0.4 * len(body):
            banks[k] = [x & 0xFFFFFF for x in f0 if (x & 0xFFFFFF) in ids]; layout[(name, v[0] == len(body), v[0] * 2 == len(body))] += 1; break
users = collections.defaultdict(list)
bset = set(banks)
for k in ix.loc:
    d = ix.get(k)
    if d[:4] != b".gao": continue
    nl = struct.unpack_from("<I", d, 16)[0]; name = d[20:20 + nl].split(b"\0")[0].decode("latin-1")
    for j in range(20, len(d) - 3):
        v = struct.unpack_from("<I", d, j)[0]
        if v in bset: users[v].append(name); break
cov = set(x for b in banks.values() for x in b)
print(f"sound-bank-like records {len(banks)} (layouts {dict(layout)}), referenced by gao: {sum(1 for b in banks if users[b])}; "
      f"Dare ids covered {len(cov)} of {len(ids)}")
for b, s in sorted(banks.items(), key=lambda x: -len(x[1]))[:6]:
    print(f"  {b:08x}: {len(s)} sounds from {collections.Counter(bank_of[x] for x in s).most_common(2)}; users {users[b][:3]}")
