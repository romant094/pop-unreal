"""Probe game/POPData.BF table: entries (u32 a, b, c, d, u32 name_len, name). Usage: popdata.py FILE [--limit N]"""
import collections, struct, sys
d = open(sys.argv[1], "rb").read(); lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 8
hdr = struct.unpack_from("<I", d, 0)[0]; p = 4; ents = []
while p + 20 <= hdr and len(ents) < 10000:
    a, b, c, e, nl = struct.unpack_from("<5I", d, p)
    if nl == 0 or nl > 260: break
    name = d[p + 20:p + 20 + nl].split(b"\0")[0].decode("latin-1"); ents.append((a, b, c, e, name)); p += 20 + nl
print(f"header {hdr:#x}, entries {len(ents)}, table end {p:#x}, file size {len(d)}")
for x in ents[:lim]: print("  ", [hex(v) for v in x[:4]], x[4])
ext = collections.Counter(n.rsplit(".", 1)[-1].lower() for *_, n in ents); print("extensions:", ext.most_common(10))
# hypothesis: c = absolute offset, b = size?
ok = sum(1 for a, b, c, e, n in ents if c + b <= len(d)); print("c+b inside file:", ok, "of", len(ents))
s = sorted((c, b) for a, b, c, e, n in ents); gaps = collections.Counter(s[i+1][0] - (s[i][0] + s[i][1]) for i in range(len(s) - 1)); print("gaps after sorting by c:", gaps.most_common(5))
