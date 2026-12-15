#!/usr/bin/env python3
"""Export lights and fog per world to JSON (extracted/scene/<world>.json), stdlib only.

Format (PoP: The Sands of Time PC; layout from Ray1Map's Jade LIGHT_Light / GRO_Struct):
  Light GRO record   u32 type = 2 (LIGHT), u32 object version,
                     u32 bits: light type (low 4 bits: 0 omni, 1 direct, 2 spot, 3 fog, 4 add material,
                     5 ambient), flags (upper 28 bits),
                     u32 colour (0xAARRGGBB, like vertex colours), [u32 specular colour if version >= 10],
                     f32 near, f32 far, f32 little alpha, f32 big alpha (spot cone angles, radians),
                     [f32 intensity if version >= 1], [f32 occlusion if >= 11], [f32 high, low if >= 13].
                     Omni/spot: near/far = attenuation start/end radius (metres). Fog: near/far = fog start/end.
  A light is placed by a .gao whose visual key points to the light record (gao matrix = transform).
Output JSON per world: {"world", "lights": [{name, type, color [r,g,b] 0..1, intensity, near, far,
  spot_inner, spot_outer, flags, position (Jade Z-up metres), position_yup (glTF/UE axes, metres),
  direction (Jade: the object's -Z axis... see "axes"), matrix (Jade row-vector rows I,J,K,T)}],
  "fog": [same fields for fog lights: color, start, end], "sky": [names of sky objects]}

Usage: scene.py UNPACKED_ROOT all|WOW_FILE OUTDIR
"""
import argparse
import glob
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gltf import zy  # noqa: E402
from jade import Index, parse_file  # noqa: E402
from level import gao_info  # noqa: E402

TYPES = {0: "omni", 1: "direct", 2: "spot", 3: "fog", 4: "add_material", 5: "ambient"}


def parse_light(d):
    if d is None or len(d) < 32 or struct.unpack_from("<I", d, 0)[0] != 2:
        return None
    ver, bits, col = struct.unpack_from("<III", d, 4)
    o = 16
    if ver >= 10:
        o += 4
    if o + 16 > len(d):
        return None
    near, far, la, ba = struct.unpack_from("<4f", d, o)
    o += 16
    inten = None
    if ver >= 1 and o + 4 <= len(d):
        inten = struct.unpack_from("<f", d, o)[0]
    return {"type": TYPES.get(bits & 15, f"type{bits & 15}"), "flags": bits >> 4, "version": ver,
            "color": [round(((col >> 16) & 255) / 255, 4), round(((col >> 8) & 255) / 255, 4),
                      round((col & 255) / 255, 4)],
            "near": round(near, 4), "far": round(far, 4), "spot_inner": round(la, 4), "spot_outer": round(ba, 4),
            "intensity": None if inten is None else round(inten, 4)}


def export(ix, wow, outdir, stats):
    data, recs, _ = parse_file(wow)
    base = os.path.basename(wow).split("_wow_")[0]
    lights, fog, sky, seen = [], [], [], set()
    for key, off, size in recs:
        if key in seen or data[off:off + 4] != b".gao":
            continue
        seen.add(key)
        g = ix.get(key) if size == 0 else data[off:off + size]
        info = gao_info(ix, g)
        if not info:
            continue
        name = (info["name"] or "").rsplit(".gao", 1)[0]
        low = name.lower()
        if "sky" in low or "ciel" in low:
            sky.append(name)
        nl = struct.unpack_from("<I", g, 16)[0]
        lt = None
        for j in range(20 + nl + 74, len(g) - 3):
            v = struct.unpack_from("<I", g, j)[0]
            if v > 0x01000000 and v in ix.loc:
                r = ix.get(v)
                if r[:4] == b"\x02\0\0\0":
                    lt = parse_light(r)
                    if lt:
                        break
        if not lt:
            continue
        m = info["matrix"]
        pos = (m[12], m[13], m[14])
        lt.update({"name": name, "position": [round(x, 4) for x in pos],
                   "position_yup": [round(x, 4) for x in zy(pos)],
                   "axis_z": [round(x, 4) for x in m[8:11]],
                   "matrix": [round(x, 6) for x in (m[0:3] + m[4:7] + m[8:11] + m[12:15])]})
        stats["types"][lt["type"]] = stats["types"].get(lt["type"], 0) + 1
        stats["versions"][lt["version"]] = stats["versions"].get(lt["version"], 0) + 1
        if lt["type"] == "fog":
            lt["start"], lt["end"] = lt["near"], lt["far"]
            fog.append(lt)
        else:
            lights.append(lt)
    with open(os.path.join(outdir, f"{base}.json"), "w") as f:
        json.dump({"world": base, "axes": "position: Jade Z-up metres; position_yup: glTF Y-up metres "
                   "(UE: x, -z, y after import); axis_z: the object's local Z axis in Jade space; "
                   "matrix: Jade rows I, J, K, T", "lights": lights, "fog": fog, "sky": sky}, f, indent=1)
    return len(lights), len(fog), len(sky)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root")
    ap.add_argument("wow")
    ap.add_argument("outdir")
    a = ap.parse_args()
    t0 = time.time()
    ix = Index(a.root)
    os.makedirs(a.outdir, exist_ok=True)
    files = sorted(glob.glob(os.path.join(a.root, "Bin", "*_wow_*.bin"))) if a.wow == "all" else [a.wow]
    stats = {"types": {}, "versions": {}}
    tot = [0, 0, 0, 0]
    for w in files:
        try:
            nl, nf, ns = export(ix, w, a.outdir, stats)
        except Exception as e:  # keep the batch going
            print(f"{os.path.basename(w)}: FAILED {type(e).__name__}: {e}", flush=True)
            continue
        tot[0] += nl
        tot[1] += nf
        tot[2] += ns
        tot[3] += 1 if nl or nf else 0
    allrec = sum(1 for k in ix.loc if ix.get(k)[:4] == b"\x02\0\0\0" and parse_light(ix.get(k)))
    print(f"{len(files)} worlds, {tot[3]} with lights/fog; lights placed {tot[0]}, fog {tot[1]}, sky objects {tot[2]}; "
          f"types {stats['types']}; versions {stats['versions']}; light records in data {allrec} "
          f"({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
