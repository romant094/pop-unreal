#!/usr/bin/env python3
"""Scripted-event objects (rampart / wall / ceiling breaks, bridges ...) as animated glTF, from the game data.

The scripted events (AI model GenericScriptedEvent, 19 trigger objects: *_TEC_SEPR01-030_BreakRempart,
*_TEC_TriggerSE01 ...) start actions on up to 15 linked objects (ACTActionSet / TRAPlayAll) and switch visibility
and collision. The linked scene objects are rigid hierarchies: a gao with a skeleton (gao list, like characters)
whose bones carry their own geometry, and an action kit with the recorded animation (usually 3 actions: 0 = rest,
1 = the event, 2 = end pose). Each object is exported as one skinned mesh with rigid weights (every piece 100 % on
its bone) so Unreal imports it like the characters (skeletal mesh + clips act_NNN).
Bone matrices are local (they equal the first animation keys). Positions are relative to the scene object; its
world matrix, the trigger(s), clip lengths and the event clip (the longest) go to extracted/scenes/_scenes.json.

Usage: scene_anims.py [UNPACKED_ROOT] [OUT_DIR]   (defaults extracted/prince, extracted/scenes)
"""
import json
import math
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import anims  # noqa: E402
from characters import add_animations, gao_name, m_inv, m_mul, mat_to_trs, scan, skeleton  # noqa: E402
from geometry import GeoError, parse_geometry  # noqa: E402
from gltf import FLOAT, UBYTE, Builder, TEX_SUB, copy_texture, material_name, zy, zy_matrix  # noqa: E402
from jade import Index  # noqa: E402
from level import alpha_mode, gao_info, material_layer  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVENT_MODEL = "GenericScriptedEvent_3200289e"


def xf(m, p, w=1.0):
    return tuple(m[r] * p[0] + m[4 + r] * p[1] + m[8 + r] * p[2] + m[12 + r] * w for r in range(3))


def export(ix, name, bones, gaos, clips, outdir, tex_dir):
    b = Builder()
    materials, images, textures, mat_of, tex_of = [], [], [], {}, {}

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
            if tk is None:
                m["pbrMetallicRoughness"]["baseColorFactor"] = [0.6, 0.6, 0.6, 1]
            else:
                if tk not in tex_of:
                    copy_texture(tex_dir, outdir, tk)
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

    # world bind matrices (Jade, relative to the scene object)
    world = []
    for bn in bones:
        world.append(bn["matrix"] if bn["parent"] < 0 else m_mul(bn["matrix"], world[bn["parent"]]))  # row vectors: local x parent
    vp, vn, vt, vc, vj, vw, prims = [], [], [], [], [], [], {}
    pieces = 0
    for bi, g in enumerate(gaos):
        info = gao_info(ix, g) if g else None
        if not info or not info["geo"]:
            continue
        try:
            geo = parse_geometry(ix.get(info["geo"]))
        except GeoError:
            continue
        W = world[bi]
        pts, nrm, uvs, col = geo["points"], geo["normals"], geo["uvs"], geo["colors"]
        rli = info.get("rli") if info.get("rli") and len(info["rli"]) >= len(pts) else None
        col = rli or col
        for el in geo["elements"]:
            mat = material_for(material_layer(ix, info["mat"], el["material"]))
            idx = prims.setdefault(mat, [])
            for p0, p1, p2, u0, u1, u2 in el["triangles"]:
                for p, u in ((p0, u0), (p1, u1), (p2, u2)):
                    idx.append(len(vp))
                    vp.append(zy(xf(W, pts[p])))
                    n = zy(xf(W, nrm[p], 0.0)) if nrm else (0.0, 1.0, 0.0)
                    ln = math.sqrt(sum(c * c for c in n)) or 1.0
                    vn.append(tuple(c / ln for c in n))
                    vt.append(uvs[u] if uvs else (0.0, 0.0))
                    c = col[p] if col else 0xFF808080
                    vc.append(((c >> 16) & 255, (c >> 8) & 255, c & 255, 255))
                    vj.append((bi, 0, 0, 0))
                    vw.append((1.0, 0.0, 0.0, 0.0))
        pieces += 1
    if not vp:
        return None
    attrs = {"POSITION": b.attr(vp, 3, minmax=True), "NORMAL": b.attr(vn, 3), "TEXCOORD_0": b.attr(vt, 2),
             "COLOR_0": b.attr(vc, 4, UBYTE, normalized=True), "JOINTS_0": b.attr(vj, 4, UBYTE), "WEIGHTS_0": b.attr(vw, 4)}
    mesh = {"name": name, "primitives": [{"attributes": attrs, "indices": b.indices(ix_), "mode": 4, "material": m}
                                         for m, ix_ in prims.items()]}
    nodes = []
    for bn in bones:
        t, q, s = mat_to_trs(zy_matrix(bn["matrix"]))
        n = {"name": bn["name"], "translation": t, "rotation": q}
        kids = [i for i, c in enumerate(bones) if c["parent"] == len(nodes)]
        if kids:
            n["children"] = kids
        nodes.append(n)
    roots = [i for i, bn in enumerate(bones) if bn["parent"] < 0]
    ibm = [zy_matrix(m_inv(W)) for W in world]
    data = struct.pack(f"<{16 * len(ibm)}f", *[x for m in ibm for x in m])
    while len(b.bin) % 4:
        b.bin.append(0)
    b.views.append({"buffer": 0, "byteOffset": len(b.bin), "byteLength": len(data)})
    b.bin += data
    b.accessors.append({"bufferView": len(b.views) - 1, "componentType": FLOAT, "count": len(ibm), "type": "MAT4"})
    ibm_acc = len(b.accessors) - 1
    nodes.append({"name": name + "_mesh", "mesh": 0, "skin": 0})
    nodes.append({"name": name, "children": roots + [len(nodes) - 1]})
    root = len(nodes) - 1
    anims_out = add_animations(b, nodes, root, bones, clips)
    gl = {"asset": {"version": "2.0", "generator": "pop-unreal tools/scene_anims.py"}, "scene": 0,
          "scenes": [{"name": name, "nodes": [root]}], "nodes": nodes, "meshes": [mesh],
          "skins": [{"name": name, "joints": list(range(len(bones))), "inverseBindMatrices": ibm_acc,
                     "skeleton": roots[0]}],
          "materials": materials, "accessors": b.accessors, "bufferViews": b.views,
          "buffers": [{"uri": f"{name}.bin", "byteLength": len(b.bin)}]}
    if anims_out:
        gl["animations"] = anims_out
    if textures:
        gl["textures"], gl["images"] = textures, images
    open(os.path.join(outdir, f"{name}.bin"), "wb").write(b.bin)
    json.dump(gl, open(os.path.join(outdir, f"{name}.gltf"), "w"), separators=(",", ":"))
    return {"pieces": pieces, "bones": len(bones), "clips": len(anims_out)}


def dur(clip):
    return max((t for g in clip.values() for k in ("pos", "rot") for t, _ in g[k]), default=0.0)


def main(argv):
    root = argv[0] if argv else os.path.join(REPO, "extracted", "prince")
    outdir = argv[1] if len(argv) > 1 else os.path.join(REPO, "extracted", "scenes")
    tex_dir = os.path.join(REPO, "extracted", "textures")
    os.makedirs(os.path.join(outdir, TEX_SUB), exist_ok=True)
    ix = Index(root)
    gao, skels, owners, _ = scan(ix)
    idx = json.load(open(os.path.join(REPO, "extracted", "ai", "dump", "_index.json")))
    events = set(idx[EVENT_MODEL]["users"])
    # trigger -> linked objects, from the gameplay object files
    links, worlds = {}, {}
    import glob
    for f in sorted(glob.glob(os.path.join(REPO, "extracted", "gameplay", "*.json"))):
        base = os.path.basename(f)[:-5]
        if base.startswith("_") or base.endswith(("_models", "_climb", "_cams")):
            continue
        for o in json.load(open(f))["objects"]:
            if o["name"] in events:
                links.setdefault(o["name"], set()).update(o["links"])
                worlds.setdefault(o["name"], set()).add(base)
    wanted = {}
    for trig, ls in links.items():
        for n in ls | {trig}:
            wanted.setdefault(n, set()).add(trig)
    owner_of = {}
    for s, own in owners.items():
        for n, k in own:
            owner_of.setdefault(n.rsplit(".gao", 1)[0], (s, k))
    out = []
    for name, trigs in sorted(wanted.items()):
        if name not in owner_of:
            continue
        s, k = owner_of[name]
        kit = anims.find_kit(ix, [gao[k]])
        if not kit:
            continue
        keys = struct.unpack_from(f"<{len(ix.get(kit)) // 4}I", ix.get(kit))
        clips = []
        for ai, ak in enumerate(keys):
            if not ak or ak not in ix.loc:
                continue
            try:
                act = anims.parse_action(ix.get(ak))
                for ii, it in enumerate(act["items"]):
                    if it["tracklists"][0] in ix.loc:
                        nm = f"act_{ai:03d}" + (f"_{ii}" if len(act["items"]) > 1 else "")
                        clips.append((nm, anims.clip(anims.parse_tracklist(ix.get(it["tracklists"][0])), it["freq"])))
            except (anims.AnimError, struct.error):
                pass
        bones = skeleton(ix, gao, skels[s])
        if any(gao_info(ix, gao[bk]) and gao_info(ix, gao[bk]).get("geo") is None for bk in skels[s]) and \
                not any((gao_info(ix, gao[bk]) or {}).get("geo") for bk in skels[s]):
            continue  # no rigid pieces: a skinned character (exported by characters.py)
        st = export(ix, name, bones, [gao.get(bk) for bk in skels[s]], clips, outdir, tex_dir)
        if not st:
            continue
        info = gao_info(ix, gao[k])
        out.append({"name": name, "triggers": sorted(trigs), "worlds": sorted(set().union(*[worlds[t] for t in trigs])),
                    "matrix": [round(x, 5) for x in info["matrix"]] if info else None,
                    "clips": [c for c, _ in clips], "durations": [round(dur(c), 2) for _, c in clips],
                    "event_clip": max(clips, key=lambda c: dur(c[1]))[0] if clips else None, **st})
        print(f"{name}: {st}", flush=True)
    json.dump(out, open(os.path.join(outdir, "_scenes.json"), "w"), indent=1)
    print(f"scene objects {len(out)}")


if __name__ == "__main__":
    main(sys.argv[1:])
