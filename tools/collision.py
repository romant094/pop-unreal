#!/usr/bin/env python3
"""Export Jade collision (ColMap / Cob) per world to glTF, stdlib only.

Format (PoP: The Sands of Time PC; layout from Ray1Map's Jade COL serializers):
  ColMap  u8 cob count, u8 activation, u8 custom bits 1, u8 custom bits 2, u32 cob keys[count].
          Referenced from a .gao (found by scanning the gao record for a ColMap key).
  Cob     u32 game material key, u8 shape type, u8 flags, then by type:
            1 box:      u32 faces, f32[3] max, f32[3] min
            2 sphere:   u32 faces, f32[3] centre, f32 radius
            3 cylinder: u32 faces, f32[3] centre, f32 radius, f32 height
            5 triangles: u32 nverts, f32[3] x nverts, u32 nfaces, f32[3] face normals x nfaces,
                         u32 nelements, elements: u16 ntris, u16 flags, u32 material id, ntris x i16[3];
                         then per element ntris x i16[3] proximity data, then a BSP (OK3) if flags & 8.
          Coordinates are in the object's local space (same matrix as the visual).
Output: OUTDIR/<world>.gltf + .bin; one node per collision object, named UCX_<object>, Y-up like gltf.py.
Boxes and cylinders become closed meshes, spheres become 8x6 UV spheres.

Usage: collision.py UNPACKED_ROOT all|WOW_FILE OUTDIR [--max-dist 1000]
"""
import argparse
import glob
import json
import math
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from gltf import Builder, zy, zy_matrix  # noqa: E402
from jade import Index, parse_file  # noqa: E402
from level import gao_info  # noqa: E402


def parse_cob(d):
    if d is None or len(d) < 6:
        return None
    typ = d[4]
    o = 6
    try:
        if typ == 1:
            mx = struct.unpack_from("<3f", d, o + 4)
            mn = struct.unpack_from("<3f", d, o + 16)
            return {"type": "box", "min": mn, "max": mx}
        if typ == 2:
            c = struct.unpack_from("<3f", d, o + 4)
            r = struct.unpack_from("<f", d, o + 16)[0]
            return {"type": "sphere", "center": c, "radius": r}
        if typ == 3:
            c = struct.unpack_from("<3f", d, o + 4)
            r, h = struct.unpack_from("<2f", d, o + 16)
            return {"type": "cylinder", "center": c, "radius": r, "height": h}
        if typ == 5:
            nv = struct.unpack_from("<I", d, o)[0]
            o += 4
            if nv > 65536 or o + 12 * nv > len(d):
                return None
            verts = [struct.unpack_from("<3f", d, o + 12 * i) for i in range(nv)]
            o += 12 * nv
            nf = struct.unpack_from("<I", d, o)[0]
            o += 4 + 12 * nf
            ne = struct.unpack_from("<I", d, o)[0]
            o += 4
            tris = []
            for _ in range(ne):
                nt, _flags, _mat = struct.unpack_from("<HHI", d, o)
                o += 8
                for t in range(nt):
                    a, b, c = struct.unpack_from("<3h", d, o + 6 * t)
                    if max(a, b, c) < nv and min(a, b, c) >= 0:
                        tris.append((a, b, c))
                o += 6 * nt
            return {"type": "triangles", "verts": verts, "tris": tris}
    except struct.error:
        return None
    return {"type": f"other{typ}"}


def find_colmaps(ix):
    """key -> [cob keys] for records that look like a ColMap (all cob keys resolve to a known shape)."""
    out = {}
    for k in ix.loc:
        d = ix.get(k)
        n = d[0] if d else 0
        if 1 <= n <= 32 and len(d) == 4 + 4 * n:
            keys = struct.unpack_from(f"<{n}I", d, 4)
            if all(c in ix.loc and len(ix.get(c)) >= 6 and ix.get(c)[4] in (1, 2, 3, 5) for c in keys):
                out[k] = list(keys)
    return out


def shape_mesh(c):
    """Cob -> (verts, tris) in local Jade space."""
    if c["type"] == "triangles":
        return c["verts"], c["tris"]
    if c["type"] == "box":
        (x0, y0, z0), (x1, y1, z1) = c["min"], c["max"]
        v = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        f = [(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1),
             (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)]
        return v, f
    if c["type"] in ("sphere", "cylinder"):
        cx, cy, cz = c["center"]
        r = c["radius"]
        seg = 12
        if c["type"] == "sphere":
            v = [(cx, cy, cz + r), (cx, cy, cz - r)]
            rings = 5
            for i in range(1, rings + 1):
                th = math.pi * i / (rings + 1)
                for j in range(seg):
                    ph = 2 * math.pi * j / seg
                    v.append((cx + r * math.sin(th) * math.cos(ph), cy + r * math.sin(th) * math.sin(ph),
                              cz + r * math.cos(th)))
            f = []
            for j in range(seg):
                f.append((0, 2 + j, 2 + (j + 1) % seg))
                last = 2 + (rings - 1) * seg
                f.append((1, last + (j + 1) % seg, last + j))
            for i in range(rings - 1):
                for j in range(seg):
                    a, b = 2 + i * seg + j, 2 + i * seg + (j + 1) % seg
                    f += [(a, a + seg, b + seg), (a, b + seg, b)]
            return v, f
        h = c["height"]
        v = [(cx + r * math.cos(2 * math.pi * j / seg), cy + r * math.sin(2 * math.pi * j / seg), cz + z)
             for z in (0.0, h) for j in range(seg)]
        f = []
        for j in range(seg):
            a, b = j, (j + 1) % seg
            f += [(a, b, b + seg), (a, b + seg, a + seg)]
        for j in range(1, seg - 1):
            f += [(0, j + 1, j), (seg, seg + j, seg + j + 1)]
        return v, f
    return [], []


def export(ix, colmaps, wow, outdir, max_dist=1000.0):
    data, recs, _ = parse_file(wow)
    base = os.path.basename(wow).split("_wow_")[0]
    b = Builder()
    nodes, meshes, mesh_of = [], [], {}
    st = {"objects": 0, "cobs": 0, "tris": 0, "types": {}}
    seen = set()
    for key, off, size in recs:
        if key in seen or data[off:off + 4] != b".gao":
            continue
        seen.add(key)
        g = ix.get(key) if size == 0 else data[off:off + size]
        cm = None
        for j in range(20, len(g) - 3):
            v = struct.unpack_from("<I", g, j)[0]
            if v in colmaps:
                cm = v
                break
        if cm is None:
            continue
        info = gao_info(ix, g)
        if not info:
            continue
        m = info["matrix"]
        if max(abs(m[12]), abs(m[13]), abs(m[14])) > max_dist:
            continue
        if cm not in mesh_of:
            vp, idx = [], []
            for ck in colmaps[cm]:
                c = parse_cob(ix.get(ck))
                if not c:
                    continue
                st["types"][c["type"]] = st["types"].get(c["type"], 0) + 1
                st["cobs"] += 1
                v, f = shape_mesh(c)
                o = len(vp)
                vp += [zy(p) for p in v]
                idx += [o + i for t in f for i in t]
            if idx:
                attrs = {"POSITION": b.attr(vp, 3, minmax=True)}
                meshes.append({"name": f"col_{cm:08x}",
                               "primitives": [{"attributes": attrs, "indices": b.indices(idx), "mode": 4}]})
                st["tris"] += len(idx) // 3
                mesh_of[cm] = len(meshes) - 1
            else:
                mesh_of[cm] = None
        if mesh_of[cm] is None:
            continue
        name = (info["name"] or f"gao_{key:08x}").rsplit(".gao", 1)[0]
        node = {"name": f"UCX_{name}", "mesh": mesh_of[cm], "extras": {"jade_key": f"{key:08x}"}}
        mat = zy_matrix([m[0], m[1], m[2], 0.0, m[4], m[5], m[6], 0.0, m[8], m[9], m[10], 0.0,
                         m[12], m[13], m[14], 1.0])
        if mat != [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]:
            node["matrix"] = mat
        nodes.append(node)
        st["objects"] += 1
    if not nodes:
        return st
    nodes.append({"name": f"{base}_collision", "children": list(range(len(nodes)))})
    gl = {"asset": {"version": "2.0", "generator": "pop-unreal tools/collision.py"}, "scene": 0,
          "scenes": [{"name": f"{base}_collision", "nodes": [len(nodes) - 1]}],
          "nodes": nodes, "meshes": meshes, "accessors": b.accessors, "bufferViews": b.views,
          "buffers": [{"uri": f"{base}.bin", "byteLength": len(b.bin)}]}
    with open(os.path.join(outdir, f"{base}.bin"), "wb") as f:
        f.write(b.bin)
    with open(os.path.join(outdir, f"{base}.gltf"), "w") as f:
        json.dump(gl, f, separators=(",", ":"))
    return st


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root")
    ap.add_argument("wow")
    ap.add_argument("outdir")
    ap.add_argument("--max-dist", type=float, default=1000.0)
    a = ap.parse_args()
    t0 = time.time()
    ix = Index(a.root)
    colmaps = find_colmaps(ix)
    os.makedirs(a.outdir, exist_ok=True)
    files = sorted(glob.glob(os.path.join(a.root, "Bin", "*_wow_*.bin"))) if a.wow == "all" else [a.wow]
    tot = {"worlds": 0, "objects": 0, "cobs": 0, "tris": 0, "types": {}}
    with open(os.path.join(a.outdir, "_export.log"), "w") as log:
        for w in files:
            try:
                st = export(ix, colmaps, w, a.outdir, a.max_dist)
            except Exception as e:  # keep the batch going
                print(f"{os.path.basename(w)}: FAILED {type(e).__name__}: {e}", flush=True)
                continue
            if st["objects"]:
                tot["worlds"] += 1
            for k in ("objects", "cobs", "tris"):
                tot[k] += st[k]
            for k, v in st["types"].items():
                tot["types"][k] = tot["types"].get(k, 0) + v
            log.write(f"{os.path.basename(w).split('_wow_')[0]}: {st['objects']} objects, {st['cobs']} cobs, "
                      f"{st['tris']} tris {st['types']}\n")
    print(f"colmaps found: {len(colmaps)}; worlds with collision {tot['worlds']}/{len(files)}, "
          f"objects {tot['objects']}, unique cobs {tot['cobs']} {tot['types']}, triangles {tot['tris']} "
          f"({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
