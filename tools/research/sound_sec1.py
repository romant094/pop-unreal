"""Section1 (0x64-byte event entries) of .sb0 banks: field histograms at each u32 offset (distinct counts,
how often the value is a section2 resource id of the same bank) + 2 hex examples (64 bytes).
Usage: sound_sec1.py BANK_DIR"""
import collections, os, struct, sys
same = collections.Counter(); idx = collections.Counter(); distinct = collections.defaultdict(set); ex = []; n = 0
for root, _, files in os.walk(sys.argv[1]):
    for fn in files:
        if not fn.endswith(".sb0"): continue
        d = open(os.path.join(root, fn), "rb").read()
        ver, n1, n2, n3, nx = struct.unpack_from("<5I", d, 0)
        if ver not in (0xA0002, 0xA0004): continue
        s2 = 0x1c + n1 * 0x64
        ids = {struct.unpack_from("<I", d, s2 + i * 0x80)[0] for i in range(n2)}
        for i in range(n1):
            e = 0x1c + i * 0x64; n += 1
            if len(ex) < 2: ex.append((fn, d[e:e + 64].hex(" ", 4)))
            for o in range(0, 0x64, 4):
                v = struct.unpack_from("<I", d, e + o)[0]; distinct[o].add(v)
                if v in ids: same[o] += 1
                if v < n2: idx[o] += 1
print(f"{n} section1 entries")
print("offset: distinct values / is a resource id of the bank / < n2 (index?)")
print(" ".join(f"+{o:02x}:{len(distinct[o])}/{same[o]}/{idx[o]}" for o in range(0, 0x64, 4)))
for fn, h in ex: print(fn, h)
