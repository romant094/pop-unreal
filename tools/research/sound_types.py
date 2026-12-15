"""Histogram of section2 resource types in all .sb0 banks; sequences (chain length) and layers (count).
Usage: sound_types.py BANK_DIR"""
import collections, os, struct, sys
c = collections.Counter(); chains = collections.Counter(); layers = collections.Counter(); ex = {}
nb = 0; n1tot = 0
for root, _, files in os.walk(sys.argv[1]):
    for fn in files:
        if not fn.endswith(".sb0"): continue
        d = open(os.path.join(root, fn), "rb").read()
        ver, n1, n2, n3, nx = struct.unpack_from("<5I", d, 0)
        if ver not in (0xA0002, 0xA0004): continue
        nb += 1; n1tot += n1
        s2 = 0x1c + n1 * 0x64; sx = s2 + n2 * 0x80
        for i in range(n2):
            e = s2 + i * 0x80; rid, t = struct.unpack_from("<II", d, e); c[t] += 1
            if t in (5, 11, 12):
                chains[struct.unpack_from("<I", d, e + 0x28)[0]] += 1; ex.setdefault(("seq", t), (fn, i))
            if t in (6, 13):
                layers[struct.unpack_from("<I", d, e + 0x20)[0]] += 1; ex.setdefault(("layer", t), (fn, i, d[e + 0x30:e + 0x58].split(b"\0")[0]))
print(f"banks {nb}, section1 entries {n1tot}, section2 types {dict(c)}")
print("sequence chain lengths:", chains.most_common(8)); print("layer counts:", layers.most_common(8)); print("examples:", ex)
