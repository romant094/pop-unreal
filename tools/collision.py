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
  GameMat u32 n, u32 ids[n], n x (u32 custom bits, f32 slide, f32 rebound, u8 sound, u8, u16) = surface
          properties; a triangle element's material id selects the entry (slide/rebound/sound type).
  Zones   (detection zones ZDM/ZDE, triggers) COL_Instance: u32 ColSet key, u8 count, u8 shared, u8 specific,
          [u8 priority, specific ZDx..., i16 activation, i16 specific, i16 crossable, i16 flags, u8 max/min LOD];
          ColSet: u8 count, u8 flag, u8 AI indices[16], ZDx[count] (shared zones).
          ZDx: u8 flag, u8 shape (1 box, 2 sphere, 3 cylinder), u8 bone index, u8 design, u32 name length
          (name not stored in binary data), shape as for Cob (without the faces count).
Output: OUTDIR/<world>.gltf + .bin; one node per collision object, named UCX_<object>, Y-up like gltf.py;
  one primitive per game material id with extras {"game_material": {id, slide, rebound, sound, bits}};
  zone nodes ZDX_<object>_<i> (extras: shape, design, bone, shared/specific) under node "<world>_zones";
  OUTDIR/<world>_zones.json with the same zone data (Jade space) for gameplay.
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
            tris, mats = [], []
            for _ in range(ne):
                nt, _flags, mat = struct.unpack_from("<HHI", d, o)
                o += 8
                for t in range(nt):
                    a, b, c = struct.unpack_from("<3h", d, o + 6 * t)
                    if max(a, b, c) < nv and min(a, b, c) >= 0:
                        tris.append((a, b, c))
                        mats.append(mat)
                o += 6 * nt
            return {"type": "triangles", "verts": verts, "tris": tris, "mats": mats,
                    "gamemat": struct.unpack_from("<I", d, 0)[0]}
    except struct.error:
        return None
    return {"type": f"other{typ}"}


def parse_gamemat(d):
    """-> {id: {...}} or None."""
    if d is None or len(d) < 4:
        return None
    n = struct.unpack_from("<I", d, 0)[0]
    if n == 0 or n > 256 or len(d) != 4 + 20 * n:
        return None
    ids = struct.unpack_from(f"<{n}I", d, 4)
    out = {}
    for i, mid in enumerate(ids):
        bits, slide, reb, snd = struct.unpack_from("<IffB", d, 4 + 4 * n + 16 * i)
        out[mid] = {"id": mid, "bits": bits, "slide": round(slide, 4), "rebound": round(reb, 4), "sound": snd}
    return out


ZSIZE = {1: 24, 2: 16, 3: 20}


def parse_zdx_list(d, o, n):
    """n ZDx from offset o -> (zones, end) or (None, o)."""
    zones = []
    for _ in range(n):
        if o + 8 > len(d):
            return None, o
        flag, typ, bone, design, _nl = struct.unpack_from("<BBBBI", d, o)
        o += 8
        if typ not in ZSIZE or o + ZSIZE[typ] > len(d):
            return None, o
        if typ == 1:
            mx, mn = struct.unpack_from("<3f", d, o), struct.unpack_from("<3f", d, o + 12)
            z = {"type": "box", "min": mn, "max": mx}
        elif typ == 2:
            z = {"type": "sphere", "center": struct.unpack_from("<3f", d, o),
                 "radius": struct.unpack_from("<f", d, o + 12)[0]}
        else:
            c = struct.unpack_from("<3f", d, o)
            r, h = struct.unpack_from("<2f", d, o + 12)
            z = {"type": "cylinder", "center": c, "radius": r, "height": h}
        z.update({"flag": flag, "bone": bone, "design": design})
        zones.append(z)
        o += ZSIZE[typ]
    return zones, o


def parse_colset(d):
    if d is None or len(d) < 18:
        return None
    n = d[0]
    if n == 0 or n > 32:
        return None
    zones, end = parse_zdx_list(d, 18, n)
    return zones if zones is not None and end == len(d) else None


def find_colsets(ix):
    return {k: z for k in ix.loc for z in [parse_colset(ix.get(k))] if z}


def parse_instance(d, colsets):
    """COL_Instance -> list of zones (shared from the ColSet + specific) or None."""
    if d is None or len(d) < 4:
        return None
    cs = struct.unpack_from("<I", d, 0)[0]
    if cs not in colsets:
        return None
    zones = [dict(z, scope="shared") for z in colsets[cs]]
    if len(d) >= 8:
        n, shared, spec = d[4], d[5], d[6]
        if n == shared + spec and spec:
            sp, _ = parse_zdx_list(d, 8, spec)
            if sp:
                zones += [dict(z, scope="specific") for z in sp]
    return zones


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


def export(ix, colmaps, wow, outdir, max_dist=1000.0, colsets=None):
    data, recs, _ = parse_file(wow)
    base = os.path.basename(wow).split("_wow_")[0]
    b = Builder()
    nodes, meshes, mesh_of = [], [], {}
    st = {"objects": 0, "cobs": 0, "tris": 0, "types": {}, "zones": 0, "zone_objects": 0, "gamemats": 0}
    zone_nodes, zone_json = [], []
    colsets = colsets or {}
    seen = set()
    for key, off, size in recs:
        if key in seen or data[off:off + 4] != b".gao":
            continue
        seen.add(key)
        g = ix.get(key) if size == 0 else data[off:off + size]
        cm, zones = None, None
        for j in range(20, len(g) - 3):
            v = struct.unpack_from("<I", g, j)[0]
            if cm is None and v in colmaps:
                cm = v
            if zones is None and v > 0x01000000 and v in ix.loc and colsets:
                zones = parse_instance(ix.get(v), colsets)
        if cm is None and not zones:
            continue
        info = gao_info(ix, g)
        if not info:
            continue
        m = info["matrix"]
        if max(abs(m[12]), abs(m[13]), abs(m[14])) > max_dist:
            continue
        name = (info["name"] or f"gao_{key:08x}").rsplit(".gao", 1)[0]
        mat = zy_matrix([m[0], m[1], m[2], 0.0, m[4], m[5], m[6], 0.0, m[8], m[9], m[10], 0.0,
                         m[12], m[13], m[14], 1.0])
        if zones:
            st["zone_objects"] += 1
            zone_json.append({"object": name, "jade_key": f"{key:08x}",
                              "matrix": [round(x, 6) for x in (m[0:3] + m[4:7] + m[8:11] + m[12:15])],
                              "zones": [{k: (list(v) if isinstance(v, tuple) else v) for k, v in z.items()}
                                        for z in zones]})
            for zi, z in enumerate(zones):
                v, f = shape_mesh(z)
                if not f:
                    continue
                attrs = {"POSITION": b.attr([zy(p) for p in v], 3, minmax=True)}
                meshes.append({"name": f"zdx_{key:08x}_{zi}", "primitives": [
                    {"attributes": attrs, "indices": b.indices([i for t in f for i in t]), "mode": 4}]})
                zn = {"name": f"ZDX_{name}_{zi}", "mesh": len(meshes) - 1,
                      "extras": {k: z[k] for k in ("type", "design", "bone", "flag", "scope")}}
                if mat != [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]:
                    zn["matrix"] = mat
                zone_nodes.append(zn)
                st["zones"] += 1
        if cm is None:
            continue
        if cm not in mesh_of:
            vp, by_mat = [], {}
            for ck in colmaps[cm]:
                c = parse_cob(ix.get(ck))
                if not c:
                    continue
                st["types"][c["type"]] = st["types"].get(c["type"], 0) + 1
                st["cobs"] += 1
                v, f = shape_mesh(c)
                gm = parse_gamemat(ix.get(c.get("gamemat"))) if c.get("gamemat") else None
                mats = c.get("mats") or [None] * len(f)
                o = len(vp)
                vp += [zy(p) for p in v]
                for t, mid in zip(f, mats):
                    props = gm.get(mid) if gm and mid is not None else None
                    keyp = json.dumps(props, sort_keys=True) if props else ("id%s" % mid if mid is not None else "none")
                    by_mat.setdefault(keyp, (props, mid, []))[2].extend(o + i for i in t)
            if by_mat:
                attrs = {"POSITION": b.attr(vp, 3, minmax=True)}
                prims = []
                for props, mid, idx in by_mat.values():
                    pr = {"attributes": attrs, "indices": b.indices(idx), "mode": 4}
                    if props:
                        pr["extras"] = {"game_material": props}
                        st["gamemats"] += 1
                    elif mid is not None:
                        pr["extras"] = {"game_material": {"id": mid}}
                    prims.append(pr)
                    st["tris"] += len(idx) // 3
                meshes.append({"name": f"col_{cm:08x}", "primitives": prims})
                mesh_of[cm] = len(meshes) - 1
            else:
                mesh_of[cm] = None
        if mesh_of[cm] is None:
            continue
        node = {"name": f"UCX_{name}", "mesh": mesh_of[cm], "extras": {"jade_key": f"{key:08x}"}}
        if mat != [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]:
            node["matrix"] = mat
        nodes.append(node)
        st["objects"] += 1
    if zone_json:
        with open(os.path.join(outdir, f"{base}_zones.json"), "w") as f:
            json.dump({"world": base, "axes": "Jade Z-up metres, object space; matrix rows I, J, K, T",
                       "objects": zone_json}, f, indent=1)
    if not nodes and not zone_nodes:
        return st
    roots = list(range(len(nodes)))
    if zone_nodes:
        z0 = len(nodes)
        nodes += zone_nodes
        nodes.append({"name": f"{base}_zones", "children": list(range(z0, len(nodes)))})
        roots.append(len(nodes) - 1)
    nodes.append({"name": f"{base}_collision", "children": roots})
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
    colsets = find_colsets(ix)
    os.makedirs(a.outdir, exist_ok=True)
    files = sorted(glob.glob(os.path.join(a.root, "Bin", "*_wow_*.bin"))) if a.wow == "all" else [a.wow]
    tot = {"worlds": 0, "objects": 0, "cobs": 0, "tris": 0, "types": {}, "zones": 0, "zone_objects": 0,
           "gamemats": 0}
    with open(os.path.join(a.outdir, "_export.log"), "w") as log:
        for w in files:
            try:
                st = export(ix, colmaps, w, a.outdir, a.max_dist, colsets)
            except Exception as e:  # keep the batch going
                print(f"{os.path.basename(w)}: FAILED {type(e).__name__}: {e}", flush=True)
                continue
            if st["objects"]:
                tot["worlds"] += 1
            for k in ("objects", "cobs", "tris", "zones", "zone_objects", "gamemats"):
                tot[k] += st[k]
            for k, v in st["types"].items():
                tot["types"][k] = tot["types"].get(k, 0) + v
            log.write(f"{os.path.basename(w).split('_wow_')[0]}: {st['objects']} objects, {st['cobs']} cobs, "
                      f"{st['tris']} tris {st['types']}\n")
    print(f"colsets found: {len(colsets)}; zones {tot['zones']} on {tot['zone_objects']} objects; "
          f"collision primitives with game material properties {tot['gamemats']}")
    print(f"colmaps found: {len(colmaps)}; worlds with collision {tot['worlds']}/{len(files)}, "
          f"objects {tot['objects']}, unique cobs {tot['cobs']} {tot['types']}, triangles {tot['tris']} "
          f"({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
