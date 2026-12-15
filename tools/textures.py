#!/usr/bin/env python3
"""Export Jade textures (top mip level) from unpacked Bin files to PNG.

Texture record layout (data of a Jade record, little-endian):
  0x00 u32 self key
  0x04 i32 -1
  0x08 u16 flags (bit 0x08: has mip chain)
  0x0A u8  file type (Ray1Map TexFileType): 10 JTX (normal case), 1 TGA, 6 raw, 9 animated, ...
  0x0B u8  colour format: 0x10 32 bpp, 0x20 24, 0x31 16, 0x40 8 bpp, 0x50 4 bpp
  0x0C u16 width, u16 height
  0x14 u32 misc (average colour?)
  0x18 u32 0xCAD01234
  0x1C u32 0x00FF00FF
  0x20 u32 0xC0DEC0DE
  0x24 u32 version-ish (1, 3, 4)
  0x28 u32 JTX pixel format: 0 BGRA8888, 1 P8 (palette key at 0x38), 5 DXT1, 7 DXT5,
           11 "AlphaIntensity_4": 4 bpp, high nibble first; palette key at 0x38 if valid, otherwise the
              nibble is intensity and alpha (v * 17) - fonts / UI. Records of exactly 0x38 + w*h/2 bytes have
              no palette slot: data at 0x38.
  0x2C u32 width, u32 height
  0x34 u32 number of extra mip levels
  0x38 u32 palette key (P8) / 0xC0000000 (DXT1)
  data: format 0 and 7 start at 0x38, formats 1, 5 and 11 at 0x3C. Mips follow the top level.
Other file types (not JTX): 1 TGA = TGA file at 0x24; 6 raw = pixels at 0x24 (8 bpp: grey);
  9 animated = list of frame texture keys (no pixels; written to _textures.json as "frames").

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
FORMATS = {0: "BGRA8888", 1: "P8", 5: "DXT1", 7: "DXT5", 11: "P4"}


def is_texture(d):
    return len(d) >= 56 and d[24:28] == TEX_MAGIC


def parse_header(d):
    w, h = struct.unpack_from("<HH", d, 0x0C)
    ver, fmt, w2, h2, mips = struct.unpack_from("<5I", d, 0x24)
    ftype = d[10]
    if ftype != 10:  # not JTX: no JTX header, format name from the file type
        fmt = {1: "TGA", 6: "RAW", 9: "ANIMATED"}.get(ftype, f"type{ftype}")
    return {"width": w, "height": h, "version": ver, "format": fmt, "mips": mips,
            "flags": d[8], "flags2": d[11], "filetype": ftype}


def decode(ix, d, hd):
    w, h, fmt = hd["width"], hd["height"], hd["format"]
    if fmt == "TGA":
        idl, cmt, it = d[0x24], d[0x25], d[0x26]
        tw, th, bpp, desc = struct.unpack_from("<HHBB", d, 0x24 + 12)
        if it != 2 or bpp not in (24, 32):
            raise ValueError(f"TGA type {it} bpp {bpp}")
        n = bpp // 8
        src = d[0x24 + 18 + idl:0x24 + 18 + idl + tw * th * n]
        if len(src) != tw * th * n:
            raise ValueError("short TGA data")
        px = bytearray(tw * th * 4)
        for y in range(th):
            sy = y if desc & 0x20 else th - 1 - y  # bottom-up unless bit 5
            for x in range(tw):
                o = (sy * tw + x) * n
                px[(y * tw + x) * 4:(y * tw + x) * 4 + 4] = bytes(
                    (src[o + 2], src[o + 1], src[o], src[o + 3] if n == 4 else 255))
        return px
    if fmt == "RAW":
        if d[11] != 0x40:
            raise ValueError(f"raw colour format {d[11]:#x}")
        src = d[0x24:0x24 + w * h]
        if len(src) != w * h:
            raise ValueError("short raw data")
        return bytes(c for v in src for c in (v, v, v, 255))
    if fmt == "ANIMATED":
        raise NotImplementedError("animated texture (frames only)")
    if fmt == 11:
        n4 = (w * h + 1) // 2
        if len(d) < 60 + n4:  # no palette slot: data right after the header at 0x38
            return decode_indexed(d[56:56 + n4], w, h, [(v * 17,) * 4 for v in range(16)], 4, high_first=True)
        pal_key = struct.unpack_from("<I", d, 56)[0]
        pal = ix.get(pal_key) if pal_key not in (0xC0000000, 0xFFFFFFFF) else None
        if pal is not None and len(pal) >= 4 + 64:
            palette = [(pal[6 + i * 4], pal[5 + i * 4], pal[4 + i * 4], pal[7 + i * 4]) for i in range(16)]
        else:  # no palette: AlphaIntensity_4, the nibble is both intensity and alpha
            palette = [(v * 17, v * 17, v * 17, v * 17) for v in range(16)]
        src = d[60:60 + (w * h + 1) // 2]
        if len(src) != (w * h + 1) // 2:
            raise ValueError("short P4 data")
        return decode_indexed(src, w, h, palette, 4, high_first=True)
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
                if hd["format"] == "ANIMATED":
                    fr = []
                    for j in range(0x24, len(d) - 3):
                        v = struct.unpack_from("<I", d, j)[0]
                        if v != k and v in ix.loc and is_texture(ix.get(v)) and v not in fr:
                            fr.append(v)
                    entry["status"] = "animated"
                    entry["frames"] = [f"{v:08x}" for v in fr]
        stats[entry["status"].split(":")[0] + " " + entry["format_name"]] = \
            stats.get(entry["status"].split(":")[0] + " " + entry["format_name"], 0) + 1
        manifest.append(entry)
        pass
    with open(os.path.join(a.outdir, "_textures.json"), "w") as f:
        json.dump(manifest, f, indent=1)
    print(f"done in {time.time() - t0:.0f}s")
    for s, n in sorted(stats.items()):
        print(f"  {s:30} {n}")


if __name__ == "__main__":
    main()
