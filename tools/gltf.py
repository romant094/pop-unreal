#!/usr/bin/env python3
"""Export a Jade world (wow Bin file) to glTF 2.0 (.gltf + .bin), stdlib only.

Compared with level.py (OBJ):
  - one node per game object, with its name and matrix (hierarchy kept, objects stay separate);
  - one mesh per (GEO, material) pair, shared by all nodes that use it (instancing);
  - glTF materials with base colour texture, alpha mode from the texture's alpha channel;
  - vertex normals (when stored) and vertex colours (COLOR_0, the game's baked lighting).

Conventions:
  - Jade is Z-up, right-handed, metres; front faces are CCW (checked against stored normals).
    glTF is Y-up, so the root node "world" rotates -90 degrees around X. Unreal converts back on import.
  - Jade row-vector matrix rows I, J, K, T stored row-major == glTF column-major matrix.
  - Vertex colour u32 = 0xAARRGGBB; alpha is not used.
  - Objects parked far away (pooled breakables, |T| > --max-dist) go under node "_parked".
  - Textures are referenced, not copied: uri = --textures/<key>.png relative to OUTDIR.

Usage: gltf.py UNPACKED_ROOT WOW_FILE OUTDIR [--textures ../textures] [--max-dist 1000]
       gltf.py UNPACKED_ROOT all OUTDIR         (every *_wow_*.bin in ROOT/Bin)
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
from geometry import GeoError, parse_geometry  # noqa: E402
from jade import Index, parse_file  # noqa: E402
from level import gao_info, material_texture  # noqa: E402

FLOAT, USHORT, UINT, UBYTE = 5126, 5123, 5125, 5121
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963
Z_UP_TO_Y_UP = [-math.sqrt(0.5), 0.0, 0.0, math.sqrt(0.5)]

_alpha_cache = None


def texture_alpha(tex_dir, key):
    """'OPAQUE', 'MASK' or 'BLEND' from the PNG alpha channel; cached in tex_dir/_alpha.json."""
    global _alpha_cache
    path = os.path.join(tex_dir, "_alpha.json")
    if _alpha_cache is None:
        try:
            _alpha_cache = json.load(open(path))
        except (OSError, ValueError):
            _alpha_cache = {}
    k = f"{key:08x}"
    if k not in _alpha_cache:
        mode = "OPAQUE"
        png = os.path.join(tex_dir, k + ".png")
        if os.path.exists(png):
            from imgcodec import read_png_rgba
            try:
                a = read_png_rgba(png)[2][3::4]
                lo = sum(1 for v in a[::3] if v < 250)
                if lo:
                    mid = sum(1 for v in a[::3] if 8 < v < 248)
                    mode = "BLEND" if mid > lo * 0.25 else "MASK"
            except (ValueError, OSError):
                pass
        _alpha_cache[k] = mode
    return _alpha_cache[k]


def save_alpha_cache(tex_dir):
    if _alpha_cache is not None:
        try:
            with open(os.path.join(tex_dir, "_alpha.json"), "w") as f:
                json.dump(_alpha_cache, f)
        except OSError:
            pass


class Builder:
    def __init__(self):
        self.bin = bytearray()
        self.views, self.accessors = [], []

    def _view(self, data, target):
        while len(self.bin) % 4:
            self.bin.append(0)
        self.views.append({"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data), "target": target})
        self.bin += data
        return len(self.views) - 1

    def attr(self, values, ncomp, ctype=FLOAT, normalized=False, minmax=False):
        fmt = {FLOAT: "f", UBYTE: "B"}[ctype]
        flat = [c for v in values for c in v]
        data = struct.pack(f"<{len(flat)}{fmt}", *flat)
        if ctype == UBYTE and (ncomp * 1) % 4:
            raise ValueError("byte attributes must be 4-aligned")
        acc = {"bufferView": self._view(data, ARRAY_BUFFER), "componentType": ctype, "count": len(values),
               "type": {2: "VEC2", 3: "VEC3", 4: "VEC4"}[ncomp]}
        if normalized:
            acc["normalized"] = True
        if minmax:
            acc["min"] = [min(v[i] for v in values) for i in range(ncomp)]
            acc["max"] = [max(v[i] for v in values) for i in range(ncomp)]
        self.accessors.append(acc)
        return len(self.accessors) - 1

    def indices(self, idx):
        big = max(idx) > 65535
        data = struct.pack(f"<{len(idx)}{'I' if big else 'H'}", *idx)
        self.accessors.append({"bufferView": self._view(data, ELEMENT_ARRAY_BUFFER),
                               "componentType": UINT if big else USHORT, "count": len(idx), "type": "SCALAR"})
        return len(self.accessors) - 1


def build_mesh(b, geo, prim_materials, name):
    """prim_materials: material index (glTF) per element. Unwelds (point, uv) pairs into vertices."""
    pts, nrm, col, uvs = geo["points"], geo["normals"], geo["colors"], geo["uvs"]
    remap, vp, vn, vc, vt = {}, [], [], [], []
    prims = []
    for el, mat in zip(geo["elements"], prim_materials):
        idx = []
        for p0, p1, p2, u0, u1, u2 in el["triangles"]:
            for p, u in ((p0, u0), (p1, u1), (p2, u2)):
                k = (p, u if uvs else 0)
                v = remap.get(k)
                if v is None:
                    v = remap[k] = len(vp)
                    vp.append(pts[p])
                    if nrm:
                        vn.append(nrm[p])
                    if col:
                        c = col[p]
                        vc.append(((c >> 16) & 255, (c >> 8) & 255, c & 255, 255))
                    if uvs:
                        vt.append(uvs[u])
                idx.append(v)
        if idx:
            prims.append((idx, mat))
    if not prims:
        return None
    attrs = {"POSITION": b.attr(vp, 3, minmax=True)}
    if nrm:
        safe = []
        for x, y, z in vn:
            ln = math.sqrt(x * x + y * y + z * z)
            safe.append((x / ln, y / ln, z / ln) if ln > 1e-6 else (0.0, 0.0, 1.0))
        attrs["NORMAL"] = b.attr(safe, 3)
    if uvs:
        attrs["TEXCOORD_0"] = b.attr(vt, 2)
    if col:
        attrs["COLOR_0"] = b.attr(vc, 4, UBYTE, normalized=True)
    out = []
    for idx, mat in prims:
        p = {"attributes": attrs, "indices": b.indices(idx), "mode": 4}
        if mat is not None:
            p["material"] = mat
        out.append(p)
    return {"name": name, "primitives": out}


def export(ix, wow, outdir, tex_rel="../textures", max_dist=1000.0, quiet=False):
    t0 = time.time()
    data, recs, _ = parse_file(wow)
    base = os.path.basename(wow).split("_wow_")[0]
    tex_dir = os.path.normpath(os.path.join(outdir, tex_rel))
    os.makedirs(outdir, exist_ok=True)

    b = Builder()
    images, textures, materials, meshes, nodes = [], [], [], [], []
    tex_of, mat_of, mesh_of, geo_cache = {}, {}, {}, {}
    stats = {"gao": 0, "nodes": 0, "meshes": 0, "geo_fail": 0, "tris": 0}

    def material_for(tk):
        if tk is not None and not os.path.exists(os.path.join(tex_dir, f"{tk:08x}.png")):
            tk = None  # texture not decodable (see textures.py): fall back to untextured
        if tk in mat_of:
            return mat_of[tk]
        if tk is None:
            materials.append({"name": "untextured", "pbrMetallicRoughness": {
                "baseColorFactor": [0.6, 0.6, 0.6, 1], "metallicFactor": 0, "roughnessFactor": 1}})
        else:
            if tk not in tex_of:
                images.append({"uri": f"{tex_rel}/{tk:08x}.png", "name": f"{tk:08x}"})
                textures.append({"source": len(images) - 1})
                tex_of[tk] = len(textures) - 1
            m = {"name": f"tex_{tk:08x}", "pbrMetallicRoughness": {
                "baseColorTexture": {"index": tex_of[tk]}, "metallicFactor": 0, "roughnessFactor": 1}}
            mode = texture_alpha(tex_dir, tk)
            if mode != "OPAQUE":
                m["alphaMode"] = mode
                m["doubleSided"] = True
                if mode == "MASK":
                    m["alphaCutoff"] = 0.5
            materials.append(m)
        mat_of[tk] = len(materials) - 1
        return mat_of[tk]

    placed, parked = [], []
    seen = set()
    for key, off, size in recs:
        if key in seen or data[off:off + 4] != b".gao":
            continue
        seen.add(key)
        stats["gao"] += 1
        info = gao_info(ix, ix.get(key) if size == 0 else data[off:off + size])
        if not info or not info["geo"]:
            continue
        gk, mk = info["geo"], info["mat"]
        if gk not in geo_cache:
            try:
                geo_cache[gk] = parse_geometry(ix.get(gk))
            except GeoError:
                geo_cache[gk] = None
        geo = geo_cache[gk]
        if geo is None:
            stats["geo_fail"] += 1
            continue
        if (gk, mk) not in mesh_of:
            mats = [material_for(material_texture(ix, mk, el["material"])) for el in geo["elements"]]
            mesh = build_mesh(b, geo, mats, f"geo_{gk:08x}_{mk:08x}")
            if mesh:
                meshes.append(mesh)
                stats["tris"] += sum(len(el["triangles"]) for el in geo["elements"])
            mesh_of[(gk, mk)] = len(meshes) - 1 if mesh else None
        mi = mesh_of[(gk, mk)]
        if mi is None:
            continue
        m = info["matrix"]
        mat = [m[0], m[1], m[2], 0.0, m[4], m[5], m[6], 0.0, m[8], m[9], m[10], 0.0, m[12], m[13], m[14], 1.0]
        node = {"name": info["name"] or f"gao_{key:08x}", "mesh": mi, "extras": {"jade_key": f"{key:08x}"}}
        if mat != [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]:
            node["matrix"] = mat
        nodes.append(node)
        (parked if max(abs(m[12]), abs(m[13]), abs(m[14])) > max_dist else placed).append(len(nodes) - 1)
        stats["nodes"] += 1
    stats["meshes"] = len(meshes)

    children = list(placed)
    if parked:
        nodes.append({"name": "_parked", "children": parked})
        children.append(len(nodes) - 1)
    nodes.append({"name": base, "rotation": Z_UP_TO_Y_UP, "children": children,
                  "extras": {"source": os.path.basename(wow), "units": "metres, Jade Z-up"}})
    gl = {
        "asset": {"version": "2.0", "generator": "pop-unreal tools/gltf.py"},
        "scene": 0,
        "scenes": [{"name": base, "nodes": [len(nodes) - 1]}],
        "nodes": nodes, "meshes": meshes, "materials": materials,
        "accessors": b.accessors, "bufferViews": b.views,
        "buffers": [{"uri": f"{base}.bin", "byteLength": len(b.bin)}],
    }
    if textures:
        gl["textures"], gl["images"] = textures, images
        gl["samplers"] = [{"wrapS": 10497, "wrapT": 10497}]
        for t in textures:
            t["sampler"] = 0
    with open(os.path.join(outdir, f"{base}.bin"), "wb") as f:
        f.write(b.bin)
    with open(os.path.join(outdir, f"{base}.gltf"), "w") as f:
        json.dump(gl, f, separators=(",", ":"))
    if not quiet:
        print(f"{base}: {stats['nodes']} nodes ({len(parked)} parked), {stats['meshes']} meshes, "
              f"{stats['tris']} unique triangles, {len(materials)} materials, "
              f"{len(b.bin) / 1e6:.1f} MB ({time.time() - t0:.1f}s)", flush=True)
    return stats


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root")
    ap.add_argument("wow", help="wow Bin file, or all")
    ap.add_argument("outdir")
    ap.add_argument("--textures", default="../textures", help="texture dir relative to OUTDIR")
    ap.add_argument("--max-dist", type=float, default=1000.0)
    a = ap.parse_args()
    ix = Index(a.root)
    tex_dir = os.path.normpath(os.path.join(a.outdir, a.textures))
    files = sorted(glob.glob(os.path.join(a.root, "Bin", "*_wow_*.bin"))) if a.wow == "all" else [a.wow]
    try:
        for w in files:
            try:
                export(ix, w, a.outdir, a.textures, a.max_dist)
            except Exception as e:  # keep the batch going; report the world
                print(f"{os.path.basename(w)}: FAILED {type(e).__name__}: {e}", flush=True)
    finally:
        save_alpha_cache(tex_dir)


if __name__ == "__main__":
    main()
