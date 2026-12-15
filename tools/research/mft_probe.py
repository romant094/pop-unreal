"""Probe .mft font: header strings, glyph table guess (entry size by autocorrelation), tail texture renders.
Usage: mft_probe.py FILE OUTDIR"""
import os, struct, sys, collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from imgcodec import write_png
d = open(sys.argv[1], "rb").read(); out = sys.argv[2]; os.makedirs(out, exist_ok=True)
H = 5248; tex = d[H:]; n = len(tex)
for w in (128, 256, 512):
    h = n // w
    if w * h == n and h >= 64: write_png(f"{out}/w{w}.png", w, h, bytes(c for v in tex for c in (255, 255, 255, v)))
hdr = d[:H]
end_name = hdr.find(b"\xcd", 8); start = hdr.rfind(b"\xcd") + 1
print("name block ends", end_name, "first non-0xCD after padding", start, "table bytes", H - start)
t = hdr[start:]
best = []
for es in range(4, 41, 2):
    m = sum(1 for i in range(len(t) - es) if t[i] == t[i + es]); best.append((m / (len(t) - es), es))
print("entry size candidates (byte self-similarity):", [es for _, es in sorted(best, reverse=True)[:5]])
print("table head:", t[:64].hex(" ", 4))
