#!/usr/bin/env python3
"""Extract game/POPData.BF (menus, fonts, UI textures) to files. Stdlib only.

Layout: u32 table_end_minus_4 (= size of the table after this field), then entries
  u32 self position in the table, u32 data offset (relative to the end of the table), u32 size, u32 0,
  u32 name length, name (with NUL; '/' separated path).
Contents (PC): 63 .dds (UI textures), 12 .mft (fonts), 3 .mgm (menus), gamepads.dat, pop4pclocal.dat.
The .mft/.mgm formats are not decoded.

Usage: popdata.py POPData.BF OUTDIR
"""
import os
import struct
import sys


def entries(d):
    tab = struct.unpack_from("<I", d, 0)[0]
    p, out = 4, []
    while p + 20 <= tab + 4:
        _, off, size, _, nl = struct.unpack_from("<5I", d, p)
        if nl == 0 or nl > 260:
            break
        name = d[p + 20:p + 20 + nl].split(b"\0")[0].decode("latin-1")
        out.append((name, off, size))
        p += 20 + nl
    return out, p


def main():
    src, outdir = sys.argv[1:3]
    d = open(src, "rb").read()
    ents, base = entries(d)
    bad = 0
    for name, off, size in ents:
        rel = os.path.normpath(name.replace("\\", "/"))
        if rel.startswith("..") or os.path.isabs(rel):
            bad += 1
            continue
        path = os.path.join(outdir, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(d[base + off:base + off + size])
    end = max(base + off + size for _, off, size in ents)
    print(f"{len(ents)} files extracted, {bad} unsafe names skipped, data ends at {end} of {len(d)} bytes")


if __name__ == "__main__":
    main()
