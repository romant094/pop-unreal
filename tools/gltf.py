#!/usr/bin/env python3
"""Export a Jade world (wow Bin file) to glTF 2.0 (.gltf + .bin), stdlib only.

Compared with level.py (OBJ):
  - one node per game object, with its name and matrix (hierarchy kept, objects stay separate);
  - one mesh per (GEO, material) pair, shared by all nodes that use it (instancing);
  - glTF materials with base colour texture; alpha mode from the Jade material layer (level.material_layer:
    copy -> OPAQUE, copy + alpha test -> MASK with the game's threshold, other blends -> BLEND; extras jade_blend /
    jade_colorop keep the original blend (add, sub, ...) and colour op (full light, diffuse x2 ...));
  - vertex normals (when stored) and vertex colours (COLOR_0, the game's baked lighting).

Conventions:
  - Jade is Z-up, right-handed, metres; front faces are CCW (checked against stored normals).
    glTF is Y-up: the conversion (x, y, z) -> (x, z, -y) is baked into vertex positions, normals and
    node matrices (M' = C M C^T), so there is no rotated root and Unreal actors get no extra roll.
    C only permutes and negates axes, so values stay bit-exact.
  - Jade row-vector matrix rows I, J, K, T stored row-major == glTF column-major matrix.
  - Vertex colour u32 = 0xAARRGGBB; alpha is not used.
  - Objects parked far away (pooled breakables, |T| > --max-dist) are dropped; with --keep-parked
    they go under node "_parked".
  - Used textures are copied from --tex-src into OUTDIR/textures/ (shared by all levels),
    uri = textures/<key>.png. Unreal 5.9 refuses image URIs outside the glTF folder.

Usage: gltf.py UNPACKED_ROOT WOW_FILE OUTDIR [--tex-src extracted/textures] [--max-dist 1000] [--keep-parked]
       gltf.py UNPACKED_ROOT all OUTDIR         (every *_wow_*.bin in ROOT/Bin)
"""
import argparse
import glob
import json
import math
import os
import shutil
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from geometry import GeoError, parse_geometry  # noqa: E402
from jade import Index, parse_file  # noqa: E402
from level import alpha_mode, gao_info, material_layer  # noqa: E402

FLOAT, USHORT, UINT, UBYTE = 5126, 5123, 5125, 5121
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963
TEX_SUB = "textures"


def zy(v):
    """Jade Z-up point/normal -> glTF Y-up: (x, y, z) -> (x, z, -y). Exact (no rounding)."""
    return (v[0], v[2], -v[1])


def zy_matrix(m):
    """Column-major 4x4 (Jade frame) -> C m C^T with C = zy. Columns I, J, K, T each get zy,
    and the column order is permuted the same way (I, K, -J)."""
    cols = [zy(m[0:3]), zy(m[4:7]), zy(m[8:11]), zy(m[12:15])]
    i, j, k, t = cols
    nj = tuple(-c for c in j)
    out = []
    for c in (i, k, nj):
        out += [c[0], c[1], c[2], 0.0]
    return out + [t[0], t[1], t[2], 1.0]



def material_name(tk, mode, blend, cutoff, colorop):
    """tex_<key>[_mask<cutoff>|_<blend>][_op<colorop>]: unique per render state, read back by tools/ue_materials.py."""
    n = f"tex_{tk:08x}"
    if mode == "MASK":
        n += f"_mask{int(round(cutoff * 255))}"
    elif mode == "BLEND":
        n += "_" + blend
    if colorop:
        n += f"_op{colorop}"
    return n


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
               "type": {1: "SCALAR", 2: "VEC2", 3: "VEC3", 4: "VEC4", 16: "MAT4"}[ncomp]}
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


def build_mesh(b, geo, prim_materials, name, rli=None):
    """prim_materials: material index (glTF) per element. Unwelds (point, uv) pairs into vertices.
    rli: per-instance vertex colours (gao visual), used instead of the GEO colours when given."""
    pts, nrm, col, uvs = geo["points"], geo["normals"], geo["colors"], geo["uvs"]
    if rli and len(rli) >= len(pts):
        col = rli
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
                    vp.append(zy(pts[p]))
                    if nrm:
                        vn.append(zy(nrm[p]))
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


def copy_texture(tex_dir, outdir, tk):
    src = os.path.join(tex_dir, f"{tk:08x}.png")
    dst = os.path.join(outdir, TEX_SUB, f"{tk:08x}.png")
    if not os.path.exists(dst) or os.path.getmtime(dst) < os.path.getmtime(src):
        shutil.copy2(src, dst)


def export(ix, wow, outdir, tex_dir, max_dist=1000.0, keep_parked=False, quiet=False):
    t0 = time.time()
    data, recs, _ = parse_file(wow)
    base = os.path.basename(wow).split("_wow_")[0]
    os.makedirs(os.path.join(outdir, TEX_SUB), exist_ok=True)

    b = Builder()
    images, textures, materials, meshes, nodes = [], [], [], [], []
    tex_of, mat_of, mesh_of, geo_cache = {}, {}, {}, {}
    stats = {"gao": 0, "nodes": 0, "meshes": 0, "geo_fail": 0, "tris": 0}

    def material_for(layer):
        tk = layer["tex"] if layer else None
        if tk is not None and not os.path.exists(os.path.join(tex_dir, f"{tk:08x}.png")):
            tk = None  # texture not decodable (see textures.py): fall back to untextured
        mode, blend = alpha_mode(layer)
        cutoff = layer["cutoff"] if mode == "MASK" else None
        colorop = layer["colorop"] if layer else 0
        mk = (tk, mode, blend, cutoff, colorop)
        if mk in mat_of:
            return mat_of[mk]
        if tk is None:
            materials.append({"name": "untextured", "pbrMetallicRoughness": {
                "baseColorFactor": [0.6, 0.6, 0.6, 1], "metallicFactor": 0, "roughnessFactor": 1}})
        else:
            if tk not in tex_of:
                copy_texture(tex_dir, outdir, tk)
                images.append({"uri": f"{TEX_SUB}/{tk:08x}.png", "name": f"{tk:08x}"})
                textures.append({"source": len(images) - 1})
                tex_of[tk] = len(textures) - 1
            m = {"name": material_name(tk, mode, blend, cutoff, colorop), "pbrMetallicRoughness": {
                "baseColorTexture": {"index": tex_of[tk]}, "metallicFactor": 0, "roughnessFactor": 1},
                "extras": {"jade_blend": blend, "jade_colorop": colorop}}
            if mode != "OPAQUE":
                m["alphaMode"] = mode
                m["doubleSided"] = True
                if mode == "MASK":
                    m["alphaCutoff"] = cutoff
            materials.append(m)
        mat_of[mk] = len(materials) - 1
        return mat_of[mk]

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
        m = info["matrix"]
        is_parked = max(abs(m[12]), abs(m[13]), abs(m[14])) > max_dist
        if is_parked and not keep_parked:
            stats["parked"] = stats.get("parked", 0) + 1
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
        rli = info.get("rli") if info.get("rli") and len(info["rli"]) >= len(geo["points"]) else None
        mkey = (gk, mk, key if rli else None)  # objects with their own vertex colours get their own mesh
        if mkey not in mesh_of:
            mats = [material_for(material_layer(ix, mk, el["material"])) for el in geo["elements"]]
            mesh = build_mesh(b, geo, mats, f"geo_{gk:08x}_{mk:08x}" + (f"_rli{key:08x}" if rli else ""), rli)
            if mesh:
                meshes.append(mesh)
                stats["tris"] += sum(len(el["triangles"]) for el in geo["elements"])
            mesh_of[mkey] = len(meshes) - 1 if mesh else None
            stats["rli"] = stats.get("rli", 0) + bool(rli and mesh)
        mi = mesh_of[mkey]
        if mi is None:
            continue
        m = info["matrix"]
        mat = zy_matrix([m[0], m[1], m[2], 0.0, m[4], m[5], m[6], 0.0,
                         m[8], m[9], m[10], 0.0, m[12], m[13], m[14], 1.0])
        node = {"name": info["name"] or f"gao_{key:08x}", "mesh": mi, "extras": {"jade_key": f"{key:08x}"}}
        if mat != [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]:
            node["matrix"] = mat
        nodes.append(node)
        (parked if is_parked else placed).append(len(nodes) - 1)
        stats["nodes"] += 1
    stats["meshes"] = len(meshes)

    children = list(placed)
    if parked:
        nodes.append({"name": "_parked", "children": parked})
        children.append(len(nodes) - 1)
    nodes.append({"name": base, "children": children,
                  "extras": {"source": os.path.basename(wow), "units": "metres, Y-up (converted from Jade Z-up)"}})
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
        print(f"{base}: {stats['nodes']} nodes ({stats.get('parked', len(parked))} parked"
              f"{'' if keep_parked else ', dropped'}), {stats['meshes']} meshes, "
              f"{stats['tris']} unique triangles, {len(materials)} materials, "
              f"{len(b.bin) / 1e6:.1f} MB ({time.time() - t0:.1f}s)", flush=True)
    return stats


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root")
    ap.add_argument("wow", help="wow Bin file, or all")
    ap.add_argument("outdir")
    ap.add_argument("--tex-src", help="decoded textures (default: OUTDIR/../textures)")
    ap.add_argument("--max-dist", type=float, default=1000.0)
    ap.add_argument("--keep-parked", action="store_true", help="export pooled objects under _parked")
    a = ap.parse_args()
    ix = Index(a.root)
    tex_dir = a.tex_src or os.path.normpath(os.path.join(a.outdir, "..", "textures"))
    files = sorted(glob.glob(os.path.join(a.root, "Bin", "*_wow_*.bin"))) if a.wow == "all" else [a.wow]
    try:
        for w in files:
            try:
                export(ix, w, a.outdir, tex_dir, a.max_dist, a.keep_parked)
            except Exception as e:  # keep the batch going; report the world
                print(f"{os.path.basename(w)}: FAILED {type(e).__name__}: {e}", flush=True)
    finally:
        save_alpha_cache(tex_dir)


if __name__ == "__main__":
    main()
