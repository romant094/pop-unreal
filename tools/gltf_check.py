#!/usr/bin/env python3
"""Check a .gltf written by gltf.py and render a preview from it (stdlib only).

Checks: buffer size, accessor ranges inside buffer views, index bounds, image files exist.
Preview: applies the full node hierarchy (including the Y-up root), converts back to Z-up
and renders with preview.render, so it shows exactly what an importer would place.

Usage: gltf_check.py FILE.gltf [--preview OUT.png] [--size 640] [--include-parked]
"""
import argparse
import json
import math
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SIZES = {5126: 4, 5125: 4, 5123: 2, 5121: 1}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
FMT = {5126: "f", 5125: "I", 5123: "H", 5121: "B"}


def mat_mul(a, b):  # column-major 4x4
    return [sum(a[k * 4 + r] * b[c * 4 + k] for k in range(4)) for c in range(4) for r in range(4)]


def node_matrix(n):
    if "matrix" in n:
        return list(n["matrix"])
    x, y, z, w = n.get("rotation", [0, 0, 0, 1])
    sx, sy, sz = n.get("scale", [1, 1, 1])
    tx, ty, tz = n.get("translation", [0, 0, 0])
    r = [1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w),
         2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w),
         2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)]
    return [r[0] * sx, r[1] * sx, r[2] * sx, 0, r[3] * sy, r[4] * sy, r[5] * sy, 0,
            r[6] * sz, r[7] * sz, r[8] * sz, 0, tx, ty, tz, 1]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("gltf")
    ap.add_argument("--preview")
    ap.add_argument("--size", type=int, default=640)
    ap.add_argument("--include-parked", action="store_true")
    a = ap.parse_args()
    d = os.path.dirname(os.path.abspath(a.gltf))
    g = json.load(open(a.gltf))
    buf = open(os.path.join(d, g["buffers"][0]["uri"]), "rb").read()
    errs = []
    if len(buf) != g["buffers"][0]["byteLength"]:
        errs.append("buffer length mismatch")
    for i, v in enumerate(g["bufferViews"]):
        if v["byteOffset"] + v["byteLength"] > len(buf):
            errs.append(f"view {i} out of buffer")

    def read(ai):
        acc = g["accessors"][ai]
        v = g["bufferViews"][acc["bufferView"]]
        n = acc["count"] * NCOMP[acc["type"]]
        if n * SIZES[acc["componentType"]] > v["byteLength"]:
            errs.append(f"accessor {ai} exceeds its view")
            return []
        vals = struct.unpack_from(f"<{n}{FMT[acc['componentType']]}", buf, v["byteOffset"])
        k = NCOMP[acc["type"]]
        return [vals[j:j + k] for j in range(0, n, k)] if k > 1 else list(vals)

    pos_cache = {}
    for mi, m in enumerate(g["meshes"]):
        for p in m["primitives"]:
            pa = p["attributes"]["POSITION"]
            if pa not in pos_cache:
                pos_cache[pa] = read(pa)
            nv = len(pos_cache[pa])
            for name, ai in p["attributes"].items():
                if g["accessors"][ai]["count"] != nv:
                    errs.append(f"mesh {mi} {name} count != POSITION count")
            idx = read(p["indices"])
            if idx and max(idx) >= nv:
                errs.append(f"mesh {mi} index out of range")
    for im in g.get("images", []):
        if not os.path.exists(os.path.join(d, im["uri"])):
            errs.append(f"missing image {im['uri']}")
    print(f"{os.path.basename(a.gltf)}: {len(g['nodes'])} nodes, {len(g['meshes'])} meshes, "
          f"{len(g.get('materials', []))} materials, {len(g.get('images', []))} images, "
          f"{len(errs)} problems")
    for e in errs[:20]:
        print("  ", e)

    if a.preview:
        from imgcodec import average_rgb, read_png_rgba
        from preview import render
        mat_col = []
        for m in g.get("materials", []):
            pbr = m.get("pbrMetallicRoughness", {})
            col = (150, 150, 150)
            if "baseColorTexture" in pbr:
                uri = g["images"][g["textures"][pbr["baseColorTexture"]["index"]]["source"]]["uri"]
                try:
                    col = average_rgb(read_png_rgba(os.path.join(d, uri))[2])
                except (OSError, ValueError):
                    pass
            mat_col.append(col)
        tris = []

        def walk(ni, parent):
            n = g["nodes"][ni]
            if n.get("name") == "_parked" and not a.include_parked:
                return
            M = mat_mul(parent, node_matrix(n))
            if "mesh" in n:
                for p in g["meshes"][n["mesh"]]["primitives"]:
                    P = pos_cache[p["attributes"]["POSITION"]]
                    W = []
                    for x, y, z in P:
                        wx = M[0] * x + M[4] * y + M[8] * z + M[12]
                        wy = M[1] * x + M[5] * y + M[9] * z + M[13]
                        wz = M[2] * x + M[6] * y + M[10] * z + M[14]
                        W.append((wx, -wz, wy))  # glTF Y-up -> Z-up for the renderer
                    col = mat_col[p["material"]] if "material" in p else (150, 150, 150)
                    idx = read(p["indices"])
                    for j in range(0, len(idx), 3):
                        tris.append((W[idx[j]], W[idx[j + 1]], W[idx[j + 2]], col))
            for c in n.get("children", []):
                walk(c, M)

        ident = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
        for ni in g["scenes"][g.get("scene", 0)]["nodes"]:
            walk(ni, ident)
        render(tris, a.preview, a.size, cull=1)
        print(f"preview: {len(tris)} triangles -> {a.preview}")
    sys.exit(1 if errs else 0)


if __name__ == "__main__":
    main()
