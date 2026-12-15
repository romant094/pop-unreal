#!/usr/bin/env python3
"""Assemble a Jade world (wow Bin file) into one textured OBJ + MTL, plus a preview PNG.

Game object (.gao) record, as far as needed here:
  0x00 ".gao", u32 version, u32 ?, u32 ?, u32 name_len, char name[name_len]
  name_end + 10: matrix 4x4 f32, Jade row-vector form: rows I, J, K (rotation*scale), T (translation);
                 the 16th value is a type field, not 1.0.
  Visual reference: first u32 in the record that is a GEO key; the next u32 is its material;
                    +18: u32 n + n x u32 vertex colours (RLI, per-instance baked lighting), n = 0 if none.
Material records:
  type 4 (multi):  u32 4, u32 0, u32 n, n x sub-material key; element material index selects one
  type 5 (single): u32 5, u32 6, ... texture layers; the first TEX key after 0x18 is used as diffuse

Usage: level.py UNPACKED_ROOT WOW_FILE OUTDIR [--textures REL_DIR] [--no-preview]
"""
import argparse
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from geometry import GeoError, is_geometry, parse_geometry  # noqa: E402
from jade import Index, parse_file  # noqa: E402
from textures import is_texture  # noqa: E402


def gao_info(ix, g):
    if g[:4] != b".gao" or len(g) < 24:
        return None
    nl = struct.unpack_from("<I", g, 16)[0]
    e = 20 + nl
    if e + 74 > len(g):
        return None
    name = g[20:e].split(b"\0")[0].decode("latin-1")
    m = struct.unpack_from("<15f", g, e + 10)
    geo = mat = None
    for j in range(e + 74, len(g) - 7, 4):
        v = struct.unpack_from("<I", g, j)[0]
        if v > 0x01000000:
            d = ix.get(v)
            if d is not None and is_geometry(d):
                geo = v
                mat = struct.unpack_from("<I", g, j + 4)[0]
                break
    rli = None
    if geo is not None and j + 22 <= len(g):
        # Visual (Ray1Map OBJ_GameObject_Visual, Montreal): geo, material, u32 draw mask, 4 bytes flags, 2 pad,
        # u32 vertex colour count, colours (u32 0xAARRGGBB): per-instance baked lighting (RLI)
        n = struct.unpack_from("<I", g, j + 18)[0]
        if 0 < n < 0x100000 and j + 22 + 4 * n <= len(g):
            rli = list(struct.unpack_from(f"<{n}I", g, j + 22))
    return {"name": name, "matrix": m, "geo": geo, "mat": mat, "rli": rli}


BLEND_NAMES = ["copy", "alpha", "alpha_premult", "alpha_dest", "alpha_dest_premult", "add", "sub", "glow",
               "ps2_shadow", "special_contrast"]


def material_layer(ix, mkey, elem_index, depth=0):
    """Texture and render state of the material used by one element (first textured layer).
    Single material (type 5, version 6): header 0x18 bytes, then 24-byte layers (layout from Ray1Map MAT_MTT):
      +0 u32 (texture id, special flags, local alpha), +4 u32 flags: bits 0-11 flags (0x10 alpha test),
      12-15 colour op (0 diffuse, 4 full light, 6 diffuse x2 ...), 16-19 blend (BLEND_NAMES), +8/+12 UV scale/speed,
      +16 u32 (top 8 bits: alpha test value), +20 texture key.
    Returns {"tex", "blend", "alpha_test", "cutoff", "colorop"} or None."""
    d = ix.get(mkey) if mkey else None
    if d is None or depth > 3 or len(d) < 8:
        return None
    t = struct.unpack_from("<I", d, 0)[0]
    if t == 4 and len(d) >= 12:
        n = struct.unpack_from("<I", d, 8)[0]
        if n == 0 or len(d) < 12 + n * 4:
            return None
        sub = struct.unpack_from("<I", d, 12 + (elem_index % n) * 4)[0]
        return material_layer(ix, sub, 0, depth + 1)
    if t != 5:
        return None
    tex = material_texture(ix, mkey, 0)
    out = {"tex": tex, "blend": 0, "alpha_test": False, "cutoff": 0.5, "colorop": 0}
    if len(d) >= 0x30 and (len(d) - 0x18) % 24 == 0:
        layers = range(0x18, len(d), 24)
        lo = next((o for o in layers if struct.unpack_from("<I", d, o + 20)[0] == tex), 0x18)
        f, r = struct.unpack_from("<I", d, lo + 4)[0], struct.unpack_from("<I", d, lo + 16)[0]
        out.update(blend=(f >> 16) & 15, alpha_test=bool(f & 0x10), colorop=(f >> 12) & 15)
        if out["alpha_test"] and r >> 24:
            out["cutoff"] = round((r >> 24) / 255, 3)
    return out


def alpha_mode(layer):
    """glTF alphaMode + Jade blend name for a material_layer() result."""
    if not layer or layer["blend"] == 0:
        return ("MASK" if layer and layer["alpha_test"] else "OPAQUE"), "copy"
    name = BLEND_NAMES[layer["blend"]] if layer["blend"] < len(BLEND_NAMES) else str(layer["blend"])
    return "BLEND", name


def material_texture(ix, mkey, elem_index, depth=0):
    d = ix.get(mkey) if mkey else None
    if d is None or depth > 3 or len(d) < 8:
        return None
    t = struct.unpack_from("<I", d, 0)[0]
    if t == 4 and len(d) >= 12:
        n = struct.unpack_from("<I", d, 8)[0]
        if n == 0 or len(d) < 12 + n * 4:
            return None
        sub = struct.unpack_from("<I", d, 12 + (elem_index % n) * 4)[0]
        return material_texture(ix, sub, 0, depth + 1)
    if t == 5:
        for j in range(0x18, len(d) - 3, 4):
            v = struct.unpack_from("<I", d, j)[0]
            if v > 0x01000000:
                td = ix.get(v)
                if td is not None and is_texture(td):
                    return v
    return None


_color_cache = {}


def tex_color(tex_dir, tkey):
    """Average colour of an exported PNG (textures.py output); grey if missing."""
    if tkey in _color_cache:
        return _color_cache[tkey]
    col = (150, 150, 150)
    path = os.path.join(tex_dir, f"{tkey:08x}.png")
    if os.path.exists(path):
        from imgcodec import average_rgb, read_png_rgba
        try:
            col = average_rgb(read_png_rgba(path)[2])
        except (ValueError, OSError):
            pass
    _color_cache[tkey] = col
    return col


def transform(p, m):
    x, y, z = p
    return (x * m[0] + y * m[4] + z * m[8] + m[12],
            x * m[1] + y * m[5] + z * m[9] + m[13],
            x * m[2] + y * m[6] + z * m[10] + m[14])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("root")
    ap.add_argument("wow")
    ap.add_argument("outdir")
    ap.add_argument("--textures", default="../textures", help="texture dir relative to OUTDIR")
    ap.add_argument("--no-preview", action="store_true")
    ap.add_argument("--preview-size", type=int, default=768)
    ap.add_argument("--max-dist", type=float, default=1000.0, help="skip objects farther than this in the preview")
    a = ap.parse_args()

    t0 = time.time()
    ix = Index(a.root)
    data, recs, _ = parse_file(a.wow)
    base = os.path.basename(a.wow).split("_wow_")[0]
    os.makedirs(a.outdir, exist_ok=True)

    geo_cache = {}
    objs = []
    stats = {"gao": 0, "with_geo": 0, "geo_fail": 0, "tris": 0}
    seen = set()
    for key, off, size in recs:
        if key in seen or data[off:off + 4] != b".gao":
            continue
        seen.add(key)
        stats["gao"] += 1
        info = gao_info(ix, ix.get(key) if size == 0 else data[off:off + size])
        if not info or not info["geo"]:
            continue
        stats["with_geo"] += 1
        gk = info["geo"]
        if gk not in geo_cache:
            try:
                geo_cache[gk] = parse_geometry(ix.get(gk))
            except GeoError:
                geo_cache[gk] = None
        geo = geo_cache[gk]
        if geo is None:
            stats["geo_fail"] += 1
            continue
        objs.append((info, geo))

    obj_path = os.path.join(a.outdir, f"{base}.obj")
    mtl_path = os.path.join(a.outdir, f"{base}.mtl")
    used_tex = set()
    preview = []
    with open(obj_path, "w") as f:
        f.write(f"# {base} assembled from {os.path.basename(a.wow)}\n# Jade units, Z-up\nmtllib {base}.mtl\n")
        vbase = tbase = 1
        for info, geo in objs:
            m = info["matrix"]
            f.write(f"o {info['name'] or 'gao'}\n")
            wp = [transform(p, m) for p in geo["points"]]
            far = max(abs(m[12]), abs(m[13]), abs(m[14]))  # pooled objects are parked far away
            for x, y, z in wp:
                f.write(f"v {x:.5f} {y:.5f} {z:.5f}\n")
            for u, v in geo["uvs"]:
                f.write(f"vt {u:.5f} {1.0 - v:.5f}\n")
            for el in geo["elements"]:
                tk = material_texture(ix, info["mat"], el["material"])
                mname = f"tex_{tk:08x}" if tk else "untextured"
                if tk:
                    used_tex.add(tk)
                col = tex_color(os.path.join(a.outdir, a.textures), tk) if tk else (150, 150, 150)
                f.write(f"usemtl {mname}\n")
                for p0, p1, p2, u0, u1, u2 in el["triangles"]:
                    if geo["uvs"]:
                        f.write(f"f {p0 + vbase}/{u0 + tbase} {p1 + vbase}/{u1 + tbase} {p2 + vbase}/{u2 + tbase}\n")
                    else:
                        f.write(f"f {p0 + vbase} {p1 + vbase} {p2 + vbase}\n")
                    if far <= a.max_dist:
                        preview.append((wp[p0], wp[p1], wp[p2], col))
                    stats["tris"] += 1
            vbase += len(geo["points"])
            tbase += len(geo["uvs"])
    with open(mtl_path, "w") as f:
        f.write("newmtl untextured\nKd 0.6 0.6 0.6\n\n")
        for tk in sorted(used_tex):
            f.write(f"newmtl tex_{tk:08x}\nKd 1 1 1\nmap_Kd {a.textures}/{tk:08x}.png\n\n")
    print(f"{base}: {stats['gao']} objects, {stats['with_geo']} with geometry "
          f"({stats['geo_fail']} unparsed), {stats['tris']} triangles, {len(used_tex)} textures "
          f"-> {obj_path} ({time.time() - t0:.0f}s)", flush=True)
    if not a.no_preview and preview:
        from preview import render
        render(preview, os.path.join(a.outdir, f"{base}_preview.png"), a.preview_size, cull=1)
        print(f"preview written ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
