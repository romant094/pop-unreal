"""Render layout variants of a 4 bpp texture to spot the right one. Usage: p4_variants.py ROOT KEY OUTDIR"""
import os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
from imgcodec import decode_indexed, write_png
ix = Index(sys.argv[1]); k = int(sys.argv[2], 16); out = sys.argv[3]; os.makedirs(out, exist_ok=True)
d = ix.get(k); w, h = struct.unpack_from("<HH", d, 0x0c); n4 = w * h // 2
off = 56 if len(d) < 60 + n4 else 60; src = d[off:off + n4]
ramp = [(v * 17,) * 3 + (255,) for v in range(16)]
write_png(f"{out}/a_high.png", w, h, decode_indexed(src, w, h, ramp, 4, high_first=True))
write_png(f"{out}/b_low.png", w, h, decode_indexed(src, w, h, ramp, 4))
write_png(f"{out}/c_swapwh.png", h, w, decode_indexed(src, h, w, ramp, 4))
write_png(f"{out}/d_8bpp_halfw.png", w // 2, h, bytes(c for v in src for c in (v, v, v, 255)))
# e: 8x8-pixel tiles (4 bytes per row in a tile) as in some console swizzles
tw, th = 32, 8; px = bytearray(w * h * 4); i = 0
for ty in range(0, h, th):
    for tx in range(0, w, tw):
        for y in range(th):
            for x in range(0, tw, 2):
                b = src[i] if i < len(src) else 0; i += 1
                for dx, v in ((0, b >> 4), (1, b & 15)):
                    o = ((ty + y) * w + tx + x + dx) * 4
                    if o + 4 <= len(px): px[o:o + 4] = bytes((v * 17,) * 3 + (255,))
write_png(f"{out}/e_tiles32x8.png", w, h, bytes(px))
print(w, h, off, len(d))
