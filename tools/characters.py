#!/usr/bin/env python3
"""Export skinned characters (skeleton + skinned meshes) to glTF 2.0 with skins, stdlib only.

Format (Prince of Persia: The Sands of Time PC, found in tools/research/*.py):
  Skeleton list   record = u32[n] keys of bone .gao, referenced by an 8-byte pointer record
                  (u32 list key, u32 0) that the character .gao (e.g. Prince.gao) points to.
                  Bone 0 is the root (Pelvis); order is the bone index used by palettes.
  Bone .gao       local matrix (relative to the parent bone) at name end + 10, like any .gao;
                  the parent is the first key inside the bone record that is another bone of the list.
  Skinned mesh    .gao (M_<Name>_<Part>) with a visual key -> GEO with skin block, or -> LOD list
                  (type 8 record: u32 8, u32 0, u8 count at +8, keys from +15; first = finest LOD);
                  material key follows the visual key. After it: u32 n, then n x (u32 bone key, u32 i):
                  the palette. GEO skin block bone index = palette index.
  GEO skin block  per bone: matrix = inverse bind (mesh space -> bone space, row vectors),
                  vertex weights (see geometry.py). M_i * W_i (W = composed bone matrix) is the same
                  for all bones of a mesh (a translation, e.g. z +1.059 m for Prince), so the stored
                  skeleton pose is the bind pose up to a few cm.

Output per skeleton: OUTDIR/<Name>.gltf + .bin, textures in OUTDIR/textures/.
  - joints = bone nodes (local matrices, Y-up baked like gltf.py), one skin per mesh part
    (one skin per character: joints = all bones, inverseBindMatrices = inverse bind world), JOINTS_0 (palette
    remapped to bones) / WEIGHTS_0 top 4, normalised.
  - mesh nodes sit at the scene root (glTF ignores their transform for skinning).

Usage: characters.py UNPACKED_ROOT OUTDIR [--tex-src extracted/textures] [--only NAME]
"""
import argparse
import json
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from geometry import GeoError, parse_geometry  # noqa: E402
from gltf import FLOAT, UBYTE, Builder, TEX_SUB, copy_texture, material_name, zy, zy_matrix  # noqa: E402
from jade import Index  # noqa: E402
import anims  # noqa: E402
from level import alpha_mode, gao_info, material_layer  # noqa: E402

SKIN_MARK = 0xC0DE2002


def is_skinned_geo(d):
    return (d is not None and len(d) > 0x2c and d[:8] == b"\x01\0\0\0\x07\0\0\0"
            and struct.unpack_from("<I", d, 0x24)[0] == SKIN_MARK)


def lod_keys(d):
    if d is None or len(d) < 19 or d[:4] != b"\x08\0\0\0":
        return []
    return [struct.unpack_from("<I", d, 15 + 4 * q)[0] for q in range(d[8]) if 19 + 4 * q <= len(d)]


def gao_name(d):
    nl = struct.unpack_from("<I", d, 16)[0]
    return d[20:20 + nl].split(b"\0")[0].decode("latin-1"), 20 + nl


def scan(ix):
    """Return (gao: key -> record, skeletons: list key -> bone keys, owners: list key -> [gao names],
    meshes: [(name, gao key, geo key, mat key, palette keys)])."""
    gao, lists = {}, {}
    for k in ix.loc:
        d = ix.get(k)
        if d[:4] == b".gao":
            gao[k] = d
    for k in ix.loc:
        d = ix.get(k)
        if len(d) >= 20 and len(d) % 4 == 0:
            ks = struct.unpack_from(f"<{len(d) // 4}I", d)
            if all(x in gao for x in ks):
                lists[k] = list(ks)
    ptr = {}
    for k in ix.loc:
        d = ix.get(k)
        if len(d) == 8:
            a, b = struct.unpack("<II", d)
            if a in lists and b == 0:
                ptr[k] = a
    skels = {a: lists[a] for a in ptr.values()}
    owners = {}
    meshes = []
    for k, d in gao.items():
        name, e = gao_name(d)
        vis = None
        for j in range(e, len(d) - 3):
            v = struct.unpack_from("<I", d, j)[0]
            if v in ptr:
                owners.setdefault(ptr[v], []).append((name, k))
            if vis is None and v > 0x01000000 and v in ix.loc:
                r = ix.get(v)
                if is_skinned_geo(r):
                    vis = (j, v)
                else:
                    lk = lod_keys(r)
                    if lk and is_skinned_geo(ix.get(lk[0])):
                        vis = (j, lk[0])
        if not vis:
            continue
        pal = None
        for j in range(vis[0] + 8, len(d) - 12):
            n = struct.unpack_from("<I", d, j)[0]
            if 0 < n < 256 and j + 4 + 8 * n <= len(d) and all(
                    struct.unpack_from("<I", d, j + 4 + 8 * q)[0] in gao for q in range(n)):
                pal = [struct.unpack_from("<I", d, j + 4 + 8 * q)[0] for q in range(n)]
                break
        if pal:
            meshes.append((name, k, vis[1], struct.unpack_from("<I", d, vis[0] + 4)[0], pal))
    return gao, skels, owners, meshes


def skeleton(ix, gao, keys):
    kset = set(keys)
    bones = []
    for k in keys:
        d = gao[k]
        info = gao_info(ix, d)
        nm, e = gao_name(d)
        if info is None:  # record too short for the full gao header: no own transform
            info = {"name": nm, "matrix": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0]}
        parent = -1
        for j in range(e + 74, len(d) - 3):
            v = struct.unpack_from("<I", d, j)[0]
            if v in kset and v != k:
                parent = keys.index(v)
                break
        m = info["matrix"]
        bones.append({"name": info["name"].rsplit(".gao", 1)[0], "parent": parent,
                      "matrix": [m[0], m[1], m[2], 0.0, m[4], m[5], m[6], 0.0,
                                 m[8], m[9], m[10], 0.0, m[12], m[13], m[14], 1.0]})
    return bones


def char_name(bones, owners, mesh_names):
    """ACT_<name> owner gao, else the most common M_<Name>_ part prefix, else another owner, else root bone."""
    act = sorted((n for n in owners if n.startswith("ACT_")), key=len)
    if act:
        return act[0].rsplit(".gao", 1)[0][4:]
    parts = [n[2:].rsplit(".gao", 1)[0].split("_")[0] for n in mesh_names if n.startswith("M_")]
    if parts:
        return max(sorted(set(parts)), key=parts.count)
    cands = sorted((n for n in owners if not n.startswith(("M_", "B_"))), key=len)
    if cands:
        return cands[0].rsplit(".gao", 1)[0]
    return bones[0]["name"].replace("B_", "").split(" ")[0]


def mat_to_trs(m):
    """Column-major 4x4 (rotation + uniform-ish scale + translation) -> (t, quat xyzw, scale)."""
    cols = [m[0:3], m[4:7], m[8:11]]
    sc = [sum(c * c for c in col) ** 0.5 or 1.0 for col in cols]
    r = [[cols[c][r] / sc[c] for c in range(3)] for r in range(3)]  # r[row][col]
    tr = r[0][0] + r[1][1] + r[2][2]
    if tr > 0:
        s = (tr + 1.0) ** 0.5 * 2
        q = ((r[2][1] - r[1][2]) / s, (r[0][2] - r[2][0]) / s, (r[1][0] - r[0][1]) / s, 0.25 * s)
    elif r[0][0] > r[1][1] and r[0][0] > r[2][2]:
        s = (1.0 + r[0][0] - r[1][1] - r[2][2]) ** 0.5 * 2
        q = (0.25 * s, (r[0][1] + r[1][0]) / s, (r[0][2] + r[2][0]) / s, (r[2][1] - r[1][2]) / s)
    elif r[1][1] > r[2][2]:
        s = (1.0 + r[1][1] - r[0][0] - r[2][2]) ** 0.5 * 2
        q = ((r[0][1] + r[1][0]) / s, 0.25 * s, (r[1][2] + r[2][1]) / s, (r[0][2] - r[2][0]) / s)
    else:
        s = (1.0 + r[2][2] - r[0][0] - r[1][1]) ** 0.5 * 2
        q = ((r[0][2] + r[2][0]) / s, (r[1][2] + r[2][1]) / s, 0.25 * s, (r[1][0] - r[0][1]) / s)
    return list(m[12:15]), list(q), sc


def zy_quat(q):
    """Jade quaternion (column-vector rotation, Z-up) -> glTF Y-up: vector part through zy."""
    return (q[0], q[2], -q[1], q[3])


def add_animations(b, nodes, root_node, bones, clips):
    """clips: [(name, {gizmo: {'rot': [(t, q)], 'pos': [(t, v)]}})] -> glTF animations."""
    out = []
    for name, ch in clips:
        samplers, channels = [], []
        for g, keys in sorted(ch.items()):
            node = root_node if g == 0xFFFF else (g if g < len(bones) else None)
            if node is None:
                continue
            for path, ks in (("rotation", keys["rot"]), ("translation", keys["pos"])):
                if not ks:
                    continue
                times = [(t,) for t, _ in ks]
                if path == "rotation":
                    vals = [zy_quat(q) for _, q in ks]
                else:
                    vals = [zy(v) for _, v in ks]
                ti = b.attr(times, 1, minmax=True)
                vi = b.attr(vals, 4 if path == "rotation" else 3)
                samplers.append({"input": ti, "output": vi, "interpolation": "LINEAR"})
                channels.append({"sampler": len(samplers) - 1, "target": {"node": node, "path": path}})
        if channels:
            out.append({"name": name, "samplers": samplers, "channels": channels})
    return out


def m_mul(a, b):
    """Row-major 4x4 product (Jade row-vector convention: p' = p * M)."""
    return [sum(a[r * 4 + k] * b[k * 4 + c] for k in range(4)) for r in range(4) for c in range(4)]


def m_inv(m):
    """Inverse of an affine row-vector 4x4 (3x3 part may contain scale)."""
    a, b, c, d, e, f, g, h, i = m[0], m[1], m[2], m[4], m[5], m[6], m[8], m[9], m[10]
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    if abs(det) < 1e-12:
        det = 1e-12
    r = [(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det,
         (f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det,
         (d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det]
    t = m[12:15]
    nt = [-(t[0] * r[0 + j] + t[1] * r[3 + j] + t[2] * r[6 + j]) for j in range(3)]
    return [r[0], r[1], r[2], 0, r[3], r[4], r[5], 0, r[6], r[7], r[8], 0, nt[0], nt[1], nt[2], 1]


def m_trans(t):
    return [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, t[0], t[1], t[2], 1]


def export_character(ix, name, bones, parts, outdir, tex_dir, clips=None):
    b = Builder()
    nodes, meshes, skins, materials, images, textures = [], [], [], [], [], []
    mat_of, tex_of = {}, {}
    stats = {"parts": 0, "verts": 0, "tris": 0, "max_infl": 0}

    def material_for(layer):
        tk = layer["tex"] if layer else None
        if tk is not None and not os.path.exists(os.path.join(tex_dir, f"{tk:08x}.png")):
            tk = None
        mode, blend = alpha_mode(layer)
        cutoff = layer["cutoff"] if mode == "MASK" else None
        colorop = layer["colorop"] if layer else 0
        key = (tk, mode, blend, cutoff, colorop)
        if key in mat_of:
            return mat_of[key]
        m = {"name": "untextured" if tk is None else material_name(tk, mode, blend, cutoff, colorop),
             "pbrMetallicRoughness": {"metallicFactor": 0, "roughnessFactor": 1}}
        if tk is None:
            m["pbrMetallicRoughness"]["baseColorFactor"] = [0.6, 0.6, 0.6, 1]
        else:
            if tk not in tex_of:
                copy_texture(tex_dir, outdir, tk)
                images.append({"uri": f"{TEX_SUB}/{tk:08x}.png", "name": f"{tk:08x}"})
                textures.append({"source": len(images) - 1, "sampler": 0})
                tex_of[tk] = len(textures) - 1
            m["pbrMetallicRoughness"]["baseColorTexture"] = {"index": tex_of[tk]}
            m["extras"] = {"jade_blend": blend, "jade_colorop": colorop}
            if mode != "OPAQUE":
                m["alphaMode"], m["doubleSided"] = mode, True
                if mode == "MASK":
                    m["alphaCutoff"] = cutoff
        materials.append(m)
        mat_of[key] = len(materials) - 1
        return mat_of[key]

    # Rest pose = bind pose from the GEO inverse bind matrices (the stored skeleton pose can differ, e.g. NightFarah
    # lies on her side). Mesh vertices are shifted by d so the lowest point is at z = 0 (feet on the ground);
    # IBM' = T(-d) * M keeps skinning identical in every animation frame.
    geos, m_of, minz = {}, {}, None
    for pname, gk, mk, pal in parts:
        try:
            geo = parse_geometry(ix.get(gk))
        except GeoError as e:
            print(f"  {pname}: GEO {gk:08x} failed: {e}")
            continue
        geos[gk] = geo
        if geo["points"]:
            z = min(p[2] for p in geo["points"])
            minz = z if minz is None else min(minz, z)
        for blk in geo["skin"] or []:
            if blk["bone"] < len(pal):
                m_of.setdefault(pal[blk["bone"]], list(blk["matrix"]))
    dz = (0.0, 0.0, -(minz or 0.0))
    world = [None] * len(bones)

    def bind_world(i):
        if world[i] is None:
            bn = bones[i]
            if bn["key"] in m_of:
                world[i] = m_mul(m_inv(m_of[bn["key"]]), m_trans(dz))
            elif bn["parent"] >= 0:
                world[i] = m_mul(bn["matrix"], bind_world(bn["parent"]))
            else:
                world[i] = list(bn["matrix"])
        return world[i]

    for i, bn in enumerate(bones):
        w = bind_world(i)
        local = m_mul(w, m_inv(bind_world(bn["parent"]))) if bn["parent"] >= 0 else w
        t, q, sc = mat_to_trs(zy_matrix(local))
        nd = {"name": bn["name"], "translation": t, "rotation": q}
        if max(abs(x - 1) for x in sc) > 1e-4:
            nd["scale"] = sc
        nodes.append(nd)
    for i, bn in enumerate(bones):
        if bn["parent"] >= 0:
            nodes[bn["parent"]].setdefault("children", []).append(i)
    roots = [i for i, bn in enumerate(bones) if bn["parent"] < 0]
    bone_index = {bn["key"]: i for i, bn in enumerate(bones)}
    mesh_nodes = []

    for pname, gk, mk, pal in parts:
        geo = geos.get(gk)
        if geo is None:
            continue
        skin = geo["skin"] or []
        palmap = [bone_index[k] for k in pal]  # palette slot -> skeleton bone (one shared skin)
        # A part may bind a bone with a different matrix than the shared skin (seen on the Prince's veil): move its
        # vertices so that p' * IBM_shared = p * IBM_part, using the vertex's dominant bone.
        fix = {}
        for blk in skin:
            if blk["bone"] < len(pal):
                own = m_mul(m_trans((-dz[0], -dz[1], -dz[2])), list(blk["matrix"]))
                shared = m_inv(bind_world(palmap[blk["bone"]]))
                if max(abs(x - y) for x, y in zip(own, shared)) > 1e-4:
                    fix[blk["bone"]] = m_mul(own, m_inv(shared))
        stats["bind_fixed"] = stats.get("bind_fixed", 0) + len(fix)
        infl = {}
        for blk in skin:
            for v, w in blk["weights"]:
                infl.setdefault(v, []).append((w, blk["bone"]))
        stats["max_infl"] = max([stats["max_infl"]] + [len(x) for x in infl.values()])
        pts, nrm, col, uvs = geo["points"], geo["normals"], geo["colors"], geo["uvs"]
        remap, vp, vn, vc, vt, vj, vw = {}, [], [], [], [], [], []
        prims = []
        for el in geo["elements"]:
            idx = []
            for p0, p1, p2, u0, u1, u2 in el["triangles"]:
                for p, u in ((p0, u0), (p1, u1), (p2, u2)):
                    key = (p, u if uvs else 0)
                    v = remap.get(key)
                    if v is None:
                        v = remap[key] = len(vp)
                        q0 = pts[p]
                        q = (q0[0] + dz[0], q0[1] + dz[1], q0[2] + dz[2])
                        nq = nrm[p] if nrm else None
                        dom = max(infl.get(p, [(1.0, 0)]))[1]
                        if dom in fix:
                            f = fix[dom]
                            q = tuple(q[0] * f[c] + q[1] * f[4 + c] + q[2] * f[8 + c] + f[12 + c] for c in range(3))
                            if nq:
                                nq = tuple(nq[0] * f[c] + nq[1] * f[4 + c] + nq[2] * f[8 + c] for c in range(3))
                        vp.append(zy(q))
                        if nrm:
                            vn.append(zy(nq))
                        if col:
                            c = col[p]
                            vc.append(((c >> 16) & 255, (c >> 8) & 255, c & 255, 255))
                        if uvs:
                            vt.append(uvs[u])
                        ws = sorted(infl.get(p, [(1.0, 0)]), reverse=True)[:4]
                        tot = sum(w for w, _ in ws) or 1.0
                        ws = [(w / tot, j) for w, j in ws] + [(0.0, 0)] * (4 - len(ws))
                        vj.append(tuple(palmap[j] if j < len(palmap) else 0 for _, j in ws))
                        vw.append(tuple(w for w, _ in ws))
                    idx.append(v)
            if idx:
                prims.append((idx, material_for(material_layer(ix, mk, el["material"]))))
        if not prims:
            continue
        attrs = {"POSITION": b.attr(vp, 3, minmax=True), "JOINTS_0": b.attr(vj, 4, UBYTE),
                 "WEIGHTS_0": b.attr(vw, 4)}
        if nrm:
            safe = []
            for x, y, z in vn:
                ln = (x * x + y * y + z * z) ** 0.5
                safe.append((x / ln, y / ln, z / ln) if ln > 1e-6 else (0.0, 1.0, 0.0))
            attrs["NORMAL"] = b.attr(safe, 3)
        if uvs:
            attrs["TEXCOORD_0"] = b.attr(vt, 2)
        if col:
            attrs["COLOR_0"] = b.attr(vc, 4, UBYTE, normalized=True)
        # all parts go into one glTF mesh (a primitive per element) -> importers build one skeletal mesh
        if not meshes:
            meshes.append({"name": name + "_mesh", "primitives": [], "extras": {"parts": []}})
        meshes[0]["primitives"] += [{"attributes": attrs, "indices": b.indices(idx), "material": m, "mode": 4}
                                    for idx, m in prims]
        meshes[0]["extras"]["parts"].append(pname)

        stats["parts"] += 1
        stats["verts"] += len(vp)
        stats["tris"] += sum(len(i) // 3 for i, _ in prims)

    if not meshes:
        return None
    # One skin for all parts (joints = every bone), so importers build one skeletal mesh; IBM = inverse bind world
    # (= T(-d) * GEO matrix for bones the GEO skin blocks list, derived from the rest pose for the others).
    ibm = [zy_matrix(m_inv(bind_world(i))) for i in range(len(bones))]
    data = struct.pack(f"<{16 * len(ibm)}f", *[x for m in ibm for x in m])
    while len(b.bin) % 4:
        b.bin.append(0)
    b.views.append({"buffer": 0, "byteOffset": len(b.bin), "byteLength": len(data)})
    b.bin += data
    b.accessors.append({"bufferView": len(b.views) - 1, "componentType": FLOAT, "count": len(ibm), "type": "MAT4"})
    skins.append({"name": name, "joints": list(range(len(bones))), "inverseBindMatrices": len(b.accessors) - 1,
                  "skeleton": roots[0]})
    nodes.append({"name": name + "_mesh", "mesh": 0, "skin": 0})
    mesh_nodes.append(len(nodes) - 1)
    nodes.append({"name": name, "children": roots + mesh_nodes,
                  "extras": {"units": "metres, Y-up (converted from Jade Z-up)"}})
    animations = add_animations(b, nodes, len(nodes) - 1, bones, clips or [])
    stats["anims"] = len(animations)
    gl = {"asset": {"version": "2.0", "generator": "pop-unreal tools/characters.py"},
          "scene": 0, "scenes": [{"name": name, "nodes": [len(nodes) - 1]}],
          "nodes": nodes, "meshes": meshes, "skins": skins, "materials": materials,
          "accessors": b.accessors, "bufferViews": b.views,
          "buffers": [{"uri": f"{name}.bin", "byteLength": len(b.bin)}]}
    if animations:
        gl["animations"] = animations
    if textures:
        gl["textures"], gl["images"] = textures, images
        gl["samplers"] = [{"wrapS": 10497, "wrapT": 10497}]
    with open(os.path.join(outdir, f"{name}.bin"), "wb") as f:
        f.write(b.bin)
    with open(os.path.join(outdir, f"{name}.gltf"), "w") as f:
        json.dump(gl, f, separators=(",", ":"))
    return stats


def context_kits(ix, gao):
    """Action kits of the context kit objects (<Char>_ActKit<Context>.gao: Beam, Column, Ladder, PushPull, Rope,
    SwingPole for the Prince). The game swaps them in at run time (AI SetActionKitPrince); each has the base kit's
    length and fills only slots that are empty there (Prince: 225-364)."""
    out = []
    for k, d in gao.items():
        name = gao_name(d)[0]
        if "_ActKit" in name:
            kit = anims.find_kit(ix, [d])
            if kit:
                out.append((name.split("_ActKit")[0], struct.unpack_from(f"<{len(ix.get(kit)) // 4}I", ix.get(kit))))
    return out


def merged_kit(ix, kit, extra_kits, name):
    """Base kit entries with empty slots filled from the character's context kits (same length, no conflicts)."""
    keys = list(struct.unpack_from(f"<{len(ix.get(kit)) // 4}I", ix.get(kit)))
    for owner, ek in extra_kits:
        if owner != name or len(ek) != len(keys) or any(b and e and b != e for b, e in zip(keys, ek)):
            continue
        keys = [b or e for b, e in zip(keys, ek)]
    return keys


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root")
    ap.add_argument("outdir")
    ap.add_argument("--tex-src")
    ap.add_argument("--only", help="export only characters whose name contains this")
    ap.add_argument("--no-anims", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    ix = Index(a.root)
    tex_dir = a.tex_src or os.path.normpath(os.path.join(a.outdir, "..", "textures"))
    os.makedirs(os.path.join(a.outdir, TEX_SUB), exist_ok=True)
    gao, skels, owners, meshes = scan(ix)
    by_skel = {}
    for mname, k, gk, mk, pal in meshes:
        hit = [s for s, ks in skels.items() if set(pal) <= set(ks)]
        if hit:
            s = max(hit, key=lambda s: len(skels[s]))
            by_skel.setdefault(s, []).append((mname.rsplit(".gao", 1)[0], gk, mk, pal))
    extra_kits = context_kits(ix, gao)
    used, summary = set(), []
    log = open(os.path.join(a.outdir, "_export.log"), "w")
    anim_fail = [0]
    for s, parts in sorted(by_skel.items(), key=lambda kv: (-len(skels[kv[0]]), kv[0])):
        bones = skeleton(ix, gao, skels[s])
        for bn, k in zip(bones, skels[s]):
            bn["key"] = k
        own = owners.get(s, [])
        name = char_name(bones, [n for n, _ in own], [p[0] + ".gao" for p in parts])
        if name in used:  # second skeleton of the same character (hair, face): tag with its root bone
            root = "".join(c if c.isalnum() else "_" for c in bones[0]["name"].replace("B_", ""))
            name = f"{name}_{root}"
        base, n = name, 2
        while name in used:
            name, n = f"{base}_{n}", n + 1
        used.add(name)
        if a.only and a.only.lower() not in name.lower():
            continue
        clips = []
        if not a.no_anims:
            kit = anims.find_kit(ix, [gao[k] for _, k in own])
            if kit:
                for ai, ak in enumerate(merged_kit(ix, kit, extra_kits, name)):
                    if not ak or ak not in ix.loc:
                        continue
                    try:
                        act = anims.parse_action(ix.get(ak))
                        for ii, it in enumerate(act["items"]):
                            tk = it["tracklists"][0]
                            if tk in ix.loc:
                                nm = f"act_{ai:03d}" + (f"_{ii}" if len(act["items"]) > 1 else "")
                                clips.append((nm, anims.clip(anims.parse_tracklist(ix.get(tk)), it["freq"])))
                    except (anims.AnimError, struct.error) as e:
                        anim_fail[0] += 1
        try:
            st = export_character(ix, name, bones, parts, a.outdir, tex_dir, clips)
        except Exception as e:  # keep the batch going
            print(f"{name}: FAILED {type(e).__name__}: {e}", flush=True)
            continue
        if st:
            summary.append((name, len(bones), st))
            log.write(f"{name}: {len(bones)} bones, {st['parts']} parts, {st['verts']} verts, "
                      f"{st['tris']} tris, max influences {st['max_infl']}, {st['anims']} animations\n")
    print(f"animations: {sum(st['anims'] for _, _, st in summary)} in "
          f"{sum(1 for _, _, st in summary if st['anims'])} characters, {anim_fail[0]} actions failed")
    print(f"{len(summary)} characters, {len(meshes)} skinned mesh gao with palette, "
          f"{sum(len(p) for p in by_skel.values())} matched to a skeleton ({time.time() - t0:.0f}s); "
          f"details in {os.path.join(a.outdir, '_export.log')}")


if __name__ == "__main__":
    main()
