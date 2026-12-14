#!/usr/bin/env python3
"""Export Jade textures (top mip level) from unpacked Bin files to PNG.

Texture record layout (data of a Jade record, little-endian):
  0x00 u32 self key
  0x04 i32 -1
  0x08 u8  flags (bit 0x08: has mip chain)
  0x09 u8  0x0A
  0x0B u8  flags2 (0x40: palettized, 0x50: format 11 textures)
  0x0C u16 width, u16 height
  0x14 u32 misc (average colour?)
  0x18 u32 0xCAD01234
  0x1C u32 0x00FF00FF
  0x20 u32 0xC0DEC0DE
  0x24 u32 version-ish (1, 3, 4)
  0x28 u32 pixel format: 0 BGRA8888, 1 P8 (palette key at 0x38), 5 DXT1, 7 DXT5, 11 unknown 4bpp
  0x2C u32 width, u32 height
  0x34 u32 number of extra mip levels
  0x38 u32 palette key (P8) / 0xC0000000 (DXT1)
  data: format 0 and 7 start at 0x38, formats 1 and 5 at 0x3C. Mips follow the top level.

The first occurrence of a texture key in a world file is a 56/60-byte descriptor only;
the full record (descriptor + pixels) appears later. jade.Index keeps the largest record.
A palette record is: u32 self key + 256 x BGRA.

Usage: textures.py UNPACKED_ROOT OUTDIR [--limit N]
"""
import argparse
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from imgcodec import decode_dxt, decode_indexed, dxt_size, write_png  # noqa: E402
from jade import Index  # noqa: E402

TEX_MAGIC = struct.pack("<I", 0xCAD01234)
FORMATS = {0: "BGRA8888", 1: "P8", 5: "DXT1", 7: "DXT5", 11: "fmt11"}


def is_texture(d):
    return len(d) >= 56 and d[24:28] == TEX_MAGIC


def parse_header(d):
    w, h = struct.unpack_from("<HH", d, 0x0C)
    ver, fmt, w2, h2, mips = struct.unpack_from("<5I", d, 0x24)
    return {"width": w, "height": h, "version": ver, "format": fmt, "mips": mips,
            "flags": d[8], "flags2": d[11]}


def decode(ix, d, hd):
    w, h, fmt = hd["width"], hd["height"], hd["format"]
    if fmt == 0:
        n = w * h * 4
        px = bytearray(d[56:56 + n])
        if len(px) != n:
            raise ValueError("short BGRA data")
        px[0::4], px[2::4] = px[2::4], px[0::4]
        return px
    if fmt == 1:
        pal_key = struct.unpack_from("<I", d, 56)[0]
        pal = ix.get(pal_key)
        if pal is None or len(pal) < 4 + 1024:
            raise ValueError(f"palette 0x{pal_key:08x} missing")
        palette = [(pal[6 + i * 4], pal[5 + i * 4], pal[4 + i * 4], pal[7 + i * 4]) for i in range(256)]
        src = d[60:60 + w * h]
        if len(src) != w * h:
            raise ValueError("short P8 data")
        return decode_indexed(src, w, h, palette, 8)
    if fmt in (5, 7):
        off = 60 if fmt == 5 else 56
        kind = 1 if fmt == 5 else 5
        src = d[off:off + dxt_size(w, h, kind)]
        if len(src) != dxt_size(w, h, kind):
            raise ValueError("short DXT data")
        return decode_dxt(src, w, h, kind)
    raise NotImplementedError(f"format {fmt}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("root")
    p.add_argument("outdir")
    p.add_argument("--limit", type=int, default=0)
    a = p.parse_args()

    ix = Index(a.root)
    os.makedirs(a.outdir, exist_ok=True)
    keys = [k for k in sorted(ix.loc) if is_texture(ix.get(k))]
    manifest = []
    stats = {}
    t0 = time.time()
    for i, k in enumerate(keys):
        if a.limit and i >= a.limit:
            break
        d = ix.get(k)
        hd = parse_header(d)
        entry = {"key": f"{k:08x}", **hd, "format_name": FORMATS.get(hd["format"], str(hd["format"])),
                 "source": os.path.relpath(ix.loc[k][0], a.root)}
        if len(d) <= 60:
            entry["status"] = "descriptor-only"
        else:
            try:
                px = decode(ix, d, hd)
                fn = f"{k:08x}.png"
                write_png(os.path.join(a.outdir, fn), hd["width"], hd["height"], px)
                entry["status"] = "ok"
                entry["file"] = fn
            except (ValueError, NotImplementedError) as e:
                entry["status"] = f"skipped: {e}"
        stats[entry["status"].split(":")[0] + " " + entry["format_name"]] = \
            stats.get(entry["status"].split(":")[0] + " " + entry["format_name"], 0) + 1
        manifest.append(entry)
        if (i + 1) % 200 == 0:
            print(f"{i + 1}/{len(keys)} textures, {time.time() - t0:.0f}s", flush=True)
    with open(os.path.join(a.outdir, "_textures.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    print(f"done in {time.time() - t0:.0f}s")
    for s, n in sorted(stats.items()):
        print(f"  {s:30} {n}")


if __name__ == "__main__":
    main()
