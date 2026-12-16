#!/usr/bin/env python3
"""Particle emitters (smoke, fire, dust, glows) from the game data -> extracted/fx/_particles.json.

A Jade particle generator is a visual record of type 0x0b (version 0x17) referenced by a .gao instead of geometry;
the record after it in the gao is its material (texture + blend, read with level.material_layer). Generator layout
(little endian; the floats sit at a 2-byte offset):
  +0 u32 type 11, +4 u32 version 23, +8 u32 max particles, +12 u32 flags, +16 u32, +20 u16,
  +22 19 floats: [0..3] emitter offsets, [4] emission rate (particles/s), [5] [6] start speed min/max (m/s),
      [7] [8] emitter radius, [9] [10] start size min/max (m), [11] [12] end size min/max, [13] [14] life min/max (s),
      [15..18] drift / damping settings (kept raw),
  +98 12 bytes, 2 floats, then 4 RGBA colours = the colour/alpha gradient over a particle's life (start .. end).
Checked on the fireball trail (yellow -> orange -> dark red, alpha fading), the impact dust (beige, fading) and the
burning-ground fires of the prologue.
Output: {"systems": {pag key hex: params}, "templates": {gao name: pag}, "worlds": {world: [{name, pag, matrix}]}}.

Usage: particles.py [UNPACKED_ROOT]   (default extracted/prince)
"""
import glob
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jade import Index, parse_file  # noqa: E402
from level import gao_info, material_layer  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAG = b"\x0b\x00\x00\x00\x17\x00\x00\x00"
TEMPLATES = ("GFX_FireBall_Smoke", "GFX_Arrow")


def find_pag(ix, d):
    for j in range(60, len(d) - 7):
        v = struct.unpack_from("<I", d, j)[0]
        if v in ix.loc:
            r = ix.get(v)
            if r is not None and r[:8] == PAG and len(r) >= 140:
                m = struct.unpack_from("<I", d, j + 4)[0]
                return v, m
    return None, None


def params(ix, key, mat):
    r = ix.get(key)
    mx, flags = struct.unpack_from("<II", r, 8)
    f = [round(x, 4) for x in struct.unpack_from("<19f", r, 22)]
    cols = [list(r[118 + 4 * i:122 + 4 * i]) for i in range(4)]
    layer = material_layer(ix, mat, 0) if mat in ix.loc else None
    tex = layer["tex"] if layer and layer.get("tex") and os.path.exists(
        os.path.join(REPO, "extracted", "textures", f"{layer['tex']:08x}.png")) else None
    return {"max": mx, "flags": flags, "rate": f[4], "speed": [f[5], f[6]], "radius": [f[7], f[8]],
            "size0": [f[9], f[10]], "size1": [f[11], f[12]], "life": [f[13], f[14]], "extra": f[15:19],
            "offset": f[0:4], "colors": cols, "texture": f"{tex:08x}" if tex else None,
            "blend": layer["blend"] if layer else 0}


def main(argv):
    root = argv[0] if argv else os.path.join(REPO, "extracted", "prince")
    ix = Index(root)
    systems, templates, worlds = {}, {}, {}

    def system(pk, mk):
        h = f"{pk:08x}"
        if h not in systems:
            try:
                systems[h] = params(ix, pk, mk)
            except struct.error:
                return None
        return h

    for k in ix.loc:
        d = ix.get(k)
        if d is not None and d[:4] == b".gao":
            i = gao_info(ix, d)
            if i and i["name"].rsplit(".gao", 1)[0] in TEMPLATES:
                pk, mk = find_pag(ix, d)
                if pk and system(pk, mk):
                    templates[i["name"].rsplit(".gao", 1)[0]] = f"{pk:08x}"
    for w in sorted(glob.glob(os.path.join(root, "**", "Bin", "*_wow_*.bin"), recursive=True)):
        base = os.path.basename(w).split("_wow_")[0]
        data, recs, _ = parse_file(w)
        seen, out = set(), []
        for key, off, size in recs:
            if key in seen or data[off:off + 4] != b".gao":
                continue
            seen.add(key)
            d = ix.get(key) if size == 0 else data[off:off + size]
            info = gao_info(ix, d)
            if not info or info["geo"]:
                continue
            pk, mk = find_pag(ix, d)
            if not pk:
                continue
            m = info["matrix"]
            if max(abs(m[12]), abs(m[13]), abs(m[14])) > 1000:  # pooled objects are parked far away
                continue
            h = system(pk, mk)
            if h:
                out.append({"name": info["name"].rsplit(".gao", 1)[0], "pag": h, "matrix": [round(x, 4) for x in m]})
        if out:
            worlds[base] = out
    os.makedirs(os.path.join(REPO, "extracted", "fx"), exist_ok=True)
    json.dump({"systems": systems, "templates": templates, "worlds": worlds},
              open(os.path.join(REPO, "extracted", "fx", "_particles.json"), "w"), indent=1)
    print(f"particle systems {len(systems)}, templates {templates}, emitters "
          f"{sum(len(v) for v in worlds.values())} in {len(worlds)} worlds, "
          f"textured {sum(1 for s in systems.values() if s['texture'])}")


if __name__ == "__main__":
    main(sys.argv[1:])
