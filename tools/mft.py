#!/usr/bin/env python3
"""Decode PoP SoT menu fonts (.mft from POPData.BF) to a PNG atlas + glyph JSON. Stdlib only.

Layout (found by tools/research/mft_probe.py): 5248-byte header, then an 8-bit alpha atlas (rest of the file).
  header: "Magm", "a Font", font name, 0xCD padding, glyph table (position varies; longest valid run):
  entries of 23 bytes: u16 character code (Windows-1251 for the Russian build), u8 width, u8 height,
  u8 x offset, u8 y = top of the glyph above the baseline, u8 advance, f32 u0, v0, u1, v1 (atlas UV).
  Checked: a test string (Cyrillic + Latin) rendered from the table lines up (tools/research/mft_render.py).
  The atlas width is not stored: it is chosen so that glyph UV sizes match the pixel sizes.
Usage: mft.py FONT_DIR OUT_DIR
"""
import glob
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from imgcodec import write_png  # noqa: E402

HDR, ENT = 5248, 23


def _entry(d, p):
    code, w, h, xo, yo, adv = struct.unpack_from("<H5B", d, p)
    u0, v0, u1, v1 = struct.unpack_from("<4f", d, p + 7)
    if not (0 <= u0 <= u1 <= 1 and 0 <= v0 <= v1 <= 1) or code == 0 or code > 0xFFFF:
        return None
    return {"code": code, "w": w, "h": h, "x": xo, "y": yo, "advance": adv,
            "uv": [round(u0, 6), round(v0, 6), round(u1, 6), round(v1, 6)]}


def glyphs(d):
    """The table position is not fixed: take the longest run of valid 23-byte entries in the header."""
    best = (0, 0)
    for p0 in range(8, HDR - ENT):
        n, p = 0, p0
        while p + ENT <= HDR and _entry(d, p):
            n += 1
            p += ENT
        if n > best[0]:
            best = (n, p0)
    n, p0 = best
    return [_entry(d, p0 + ENT * i) for i in range(n)], p0


def main():
    src, outdir = sys.argv[1:3]
    os.makedirs(outdir, exist_ok=True)
    n_ok = 0
    for f in sorted(glob.glob(os.path.join(src, "*.mft"))):
        d = open(f, "rb").read()
        tex = d[HDR:]
        gl, table_at = glyphs(d)
        best = None
        for w in (64, 128, 256, 512, 1024):
            h = len(tex) // w
            if w * h != len(tex) or not gl:
                continue
            err = sum(abs((g["uv"][2] - g["uv"][0]) * w - g["w"]) + abs((g["uv"][3] - g["uv"][1]) * h - g["h"])
                      for g in gl) / len(gl)
            if best is None or err < best[0]:
                best = (err, w, h)
        if not best:
            print(f"{os.path.basename(f)}: no atlas size fits")
            continue
        err, w, h = best
        base = os.path.splitext(os.path.basename(f))[0].replace(" ", "_")
        write_png(os.path.join(outdir, base + ".png"), w, h, bytes(c for v in tex for c in (255, 255, 255, v)))
        chars = [g for g in gl]
        for g in chars:
            try:
                g["char"] = bytes([g["code"]]).decode("cp1251") if g["code"] < 256 else chr(g["code"])
            except UnicodeDecodeError:
                g["char"] = None
        json.dump({"font": base, "atlas": base + ".png", "width": w, "height": h, "uv_pixel_error": round(err, 3),
                   "glyphs": chars}, open(os.path.join(outdir, base + ".json"), "w"), ensure_ascii=False, indent=0)
        print(f"{base}: {len(gl)} glyphs (table at {table_at}), atlas {w}x{h}, mean UV/pixel mismatch {err:.2f} px")
        n_ok += 1
    print(f"{n_ok} fonts decoded")


if __name__ == "__main__":
    main()
