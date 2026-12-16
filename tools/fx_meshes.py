#!/usr/bin/env python3
"""Projectile visuals from the game data -> extracted/fx/<name>.gltf (static meshes).

The projectile templates of the scripted volleys (AI model Arrow: ScriptEvent_FireBall, ScriptEvent_Arrow) are
gao objects; the fireball's own record has no geometry, its look is in the GFX objects it lists (a gao key list:
GFX_FireBall = the fire shell, GFX_FireBall_Rock = the stone, GFX_FireBall_Smoke = particles only, no geometry).
Each template is exported as one glTF scene: its own geometry (if any) and that of its listed GFX objects, the template's own geometry relative to itself, the GFX parts with their own (local) matrices.

Usage: fx_meshes.py [UNPACKED_ROOT] [OUT_DIR]   (defaults extracted/prince, extracted/fx)
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from characters import m_inv, m_mul  # noqa: E402
from geometry import GeoError, parse_geometry  # noqa: E402
from gltf import Builder, TEX_SUB, build_mesh, copy_texture, material_name, zy_matrix  # noqa: E402
from jade import Index  # noqa: E402
from level import alpha_mode, gao_info, material_layer  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = ["ScriptEvent_FireBall", "ScriptEvent_Arrow"]


def m16(m):
    return [m[0], m[1], m[2], 0.0, m[4], m[5], m[6], 0.0, m[8], m[9], m[10], 0.0, m[12], m[13], m[14], 1.0]


def main(argv):
    ix = Index(argv[0] if argv else os.path.join(REPO, "extracted", "prince"))
    out = argv[1] if len(argv) > 1 else os.path.join(REPO, "extracted", "fx")
    tex_dir = os.path.join(REPO, "extracted", "textures")
    os.makedirs(os.path.join(out, TEX_SUB), exist_ok=True)
    gaos = {}
    for k in ix.loc:
        d = ix.get(k)
        if d is not None and d[:4] == b".gao":
            i = gao_info(ix, d)
            if i:
                gaos.setdefault(i["name"].rsplit(".gao", 1)[0], (k, d, i))
    for name in TEMPLATES:
        if name not in gaos:
            continue
        k, d, info = gaos[name]
        parts = [(name, info)]
        for j in range(20, len(d) - 3):  # a gao key list (pointer record -> list of gao keys)
            v = struct.unpack_from("<I", d, j)[0]
            r = ix.get(v) if v and v in ix.loc else None
            if r is not None and len(r) == 8:
                lst = ix.get(struct.unpack_from("<I", r)[0]) if struct.unpack_from("<I", r)[0] in ix.loc else None
                if lst is not None and len(lst) % 4 == 0 and lst:
                    keys = struct.unpack_from(f"<{len(lst) // 4}I", lst)
                    if all(ix.get(x) is not None and ix.get(x)[:4] == b".gao" for x in keys if x in ix.loc) and \
                            all(x in ix.loc for x in keys):
                        parts += [(gao_info(ix, ix.get(x))["name"], gao_info(ix, ix.get(x))) for x in keys]
                        break
        b = Builder()
        materials, images, textures, nodes, meshes, mat_of, tex_of = [], [], [], [], [], {}, {}

        def material_for(layer):
            tk = layer["tex"] if layer else None
            if tk is not None and not os.path.exists(os.path.join(tex_dir, f"{tk:08x}.png")):
                tk = None
            mode, blend = alpha_mode(layer)
            cutoff = layer["cutoff"] if mode == "MASK" else None
            colorop = layer["colorop"] if layer else 0
            key = (tk, mode, blend, cutoff, colorop)
            if key not in mat_of:
                m = {"name": "untextured" if tk is None else material_name(tk, mode, blend, cutoff, colorop),
                     "pbrMetallicRoughness": {"metallicFactor": 0, "roughnessFactor": 1}}
                if tk is not None:
                    if tk not in tex_of:
                        copy_texture(tex_dir, out, tk)
                        images.append({"uri": f"{TEX_SUB}/{tk:08x}.png", "name": f"{tk:08x}"})
                        textures.append({"source": len(images) - 1})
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

        inv_root = m_inv(m16(info["matrix"]))
        names = []
        for pname, pi in parts:
            if not pi or not pi["geo"]:
                continue
            try:
                geo = parse_geometry(ix.get(pi["geo"]))
            except GeoError:
                continue
            mats = [material_for(material_layer(ix, pi["mat"], el["material"])) for el in geo["elements"]]
            mesh = build_mesh(b, geo, mats, pname)
            if not mesh:
                continue
            meshes.append(mesh)
            # the template's own geometry sits at the template; the listed GFX parts are stored around the origin and
            # attached to the template at run time, so their matrix is already local
            rel = m_mul(m16(pi["matrix"]), inv_root) if pname == name else m16(pi["matrix"])
            nodes.append({"name": pname.rsplit(".gao", 1)[0], "mesh": len(meshes) - 1, "matrix": zy_matrix(rel)})
            names.append(pname)
        if not meshes:
            print(f"{name}: no geometry")
            continue
        # parts with the same placement share one mesh (one Unreal static mesh per projectile)
        if len({json.dumps(n["matrix"]) for n in nodes}) == 1 and len(meshes) > 1:
            meshes = [{"name": name, "primitives": [p for m in meshes for p in m["primitives"]]}]
            nodes = [{"name": name + "_mesh", "mesh": 0, "matrix": nodes[0]["matrix"]}]
        nodes.append({"name": name, "children": list(range(len(nodes)))})
        gl = {"asset": {"version": "2.0", "generator": "pop-unreal tools/fx_meshes.py"}, "scene": 0,
              "scenes": [{"name": name, "nodes": [len(nodes) - 1]}], "nodes": nodes, "meshes": meshes,
              "materials": materials, "accessors": b.accessors, "bufferViews": b.views,
              "buffers": [{"uri": f"{name}.bin", "byteLength": len(b.bin)}]}
        if textures:
            gl["textures"], gl["images"] = textures, images
        open(os.path.join(out, f"{name}.bin"), "wb").write(b.bin)
        json.dump(gl, open(os.path.join(out, f"{name}.gltf"), "w"))
        print(f"{name}: {names}")


if __name__ == "__main__":
    main(sys.argv[1:])
