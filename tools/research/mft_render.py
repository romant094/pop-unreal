"""Render a text line with a decoded font (mft.py output) to check glyph table + code page.
Usage: mft_render.py FONT.json TEXT OUT.png"""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from imgcodec import read_png_rgba, write_png
f = json.load(open(sys.argv[1])); W, H, px = read_png_rgba(os.path.join(os.path.dirname(sys.argv[1]), f["atlas"]))
by = {g["char"]: g for g in f["glyphs"] if g.get("char")}
text = sys.argv[2]; base = max(g["y"] for g in f["glyphs"]); lh = base + max(g["h"] for g in f["glyphs"]) + 4
width = sum(by[c]["advance"] if c in by else 8 for c in text) + 8
out = bytearray([30, 50, 80, 255] * (width * lh)); x = 4
for c in text:
    g = by.get(c)
    if not g: x += 8; continue
    u0, v0 = int(round(g["uv"][0] * W)), int(round(g["uv"][1] * H))
    for yy in range(g["h"]):
        for xx in range(g["w"]):
            a = px[((v0 + yy) * W + u0 + xx) * 4 + 3]
            tx, ty = x + g["x"] + xx, 2 + base - g["y"] + yy
            if 0 <= tx < width and 0 <= ty < lh and a:
                o = (ty * width + tx) * 4
                for k in range(3): out[o + k] = (out[o + k] * (255 - a) + 255 * a) // 255
    x += g["advance"]
write_png(sys.argv[3], width, lh, bytes(out))
