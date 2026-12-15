"""Jade geometric object (GEO) parser — Prince of Persia: The Sands of Time PC.

Record data layout (little-endian):
  0x00 u32 type = 1
  0x04 u32 version = 7
  0x08 u32 flags     bit 0x1: normals stored (count = num_points)
  0x0C u32 ?
  0x10 u32 num_points
  0x14 u32 colour count (Ray1Map: ColorsCount)
  0x18 u32 has_colors (non-zero: colour count x u32 colour)
  0x1C u32 num_uvs
  0x20 u32 num_elements
  0x24 u32 skin marker 0xC0DE2002, or 0
  0x28 u32 skin: high u16 = number of bone blocks; without skin: i32 has_normals
          (with skin, the i32 has_normals follows the skin block; normals also follow flags & 1 elsewhere)
  [skin]  per bone block: u16 bone, u16 n, f32[16] matrix, u32 ?, n x (u16 vertex, u16 weight_hi)
          weight is the upper 16 bits of an IEEE float; followed by u32 (usually present)
  points    num_points x f32[3]
  normals   num_points x f32[3]        if flags & 1
  colors    num_points x u32           if has_colors
  uvs       num_uvs x f32[2]
  elements  num_elements x (u32 num_triangles, u32 material_index)
  triangles sum(num_triangles) x (u16 p0, p1, p2, u16 uv0, uv1, uv2, u32 smoothing)
  [more data follows: PC-specific buffers; not needed]
"""
import struct

GEO_HEAD = b"\x01\x00\x00\x00\x07\x00\x00\x00"
SKIN_MARK = 0xC0DE2002


class GeoError(ValueError):
    pass


def is_geometry(d):
    return len(d) >= 44 and d[:8] == GEO_HEAD


def _parse_body(d, o, h, want_skin=None, has_normals=None):
    t, ver, flags, unk, npt, ncolors, hascol, nuv, nel, x1, x2 = h
    pts = [struct.unpack_from("<3f", d, o + i * 12) for i in range(npt)]
    o += npt * 12
    nrm = None
    if (flags & 1) if has_normals is None else has_normals:
        nrm = [struct.unpack_from("<3f", d, o + i * 12) for i in range(npt)]
        o += npt * 12
    col = None
    if hascol and ncolors:
        col = list(struct.unpack_from(f"<{ncolors}I", d, o))
        o += ncolors * 4
        if ncolors < npt:  # fewer colours than points: pad (seen only in a few skinned ropes)
            col += [col[-1]] * (npt - ncolors)
    uvs = [struct.unpack_from("<2f", d, o + i * 8) for i in range(nuv)]
    o += nuv * 8
    if nel > 4096:
        raise GeoError("too many elements")
    els = [struct.unpack_from("<II", d, o + i * 8) for i in range(nel)]
    o += nel * 8
    elements = []
    for ntri, mat in els:
        if o + ntri * 16 > len(d):
            raise GeoError("triangles overrun")
        tris = []
        for i in range(ntri):
            p0, p1, p2, u0, u1, u2, sm = struct.unpack_from("<6HI", d, o + i * 16)
            if max(p0, p1, p2) >= npt or (nuv and max(u0, u1, u2) >= nuv):
                raise GeoError("index out of range")
            tris.append((p0, p1, p2, u0, u1, u2))
        o += ntri * 16
        elements.append({"material": mat, "triangles": tris})
    return {"points": pts, "normals": nrm, "colors": col, "uvs": uvs, "elements": elements,
            "skin": want_skin, "end": o}


def parse_geometry(d):
    if not is_geometry(d):
        raise GeoError("not a GEO record")
    h = struct.unpack_from("<11I", d, 0)
    o = 44
    skin = None
    if h[9] == SKIN_MARK:
        nb = h[10] >> 16
        skin = []
        for _ in range(nb):
            bone, n = struct.unpack_from("<HH", d, o)
            m = struct.unpack_from("<16f", d, o + 4)
            ws = []
            for i in range(n):
                v, w = struct.unpack_from("<HH", d, o + 72 + i * 4)
                ws.append((v, struct.unpack("<f", struct.pack("<I", w << 16))[0]))
            skin.append({"bone": bone, "matrix": m, "weights": ws})
            o += 72 + n * 4
        last = None
        try:  # Montreal: i32 has_normals right after the skin block (Ray1Map GEO_GeometricObject)
            return _parse_body(d, o + 4, h, skin, has_normals=struct.unpack_from("<i", d, o)[0] != 0)
        except (GeoError, struct.error) as e:
            last = e
        for extra in (4, 0, 8):
            try:
                return _parse_body(d, o + extra, h, skin)
            except (GeoError, struct.error) as e:
                last = e
        raise GeoError(f"skinned body not found: {last}")
    try:
        return _parse_body(d, o, h)
    except struct.error as e:
        raise GeoError(str(e))


def write_obj(path, geo, name="mesh", mtl_names=None):
    """mtl_names: optional {material_index: material_name}; uses usemtl per element."""
    with open(path, "w") as f:
        f.write(f"# Jade GEO {name}\no {name}\n")
        for x, y, z in geo["points"]:
            f.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
        for u, v in geo["uvs"]:
            f.write(f"vt {u:.6f} {1.0 - v:.6f}\n")
        has_uv = bool(geo["uvs"])
        for el in geo["elements"]:
            mname = (mtl_names or {}).get(el["material"], f"mat{el['material']}")
            f.write(f"usemtl {mname}\n")
            for p0, p1, p2, u0, u1, u2 in el["triangles"]:
                if has_uv:
                    f.write(f"f {p0 + 1}/{u0 + 1} {p1 + 1}/{u1 + 1} {p2 + 1}/{u2 + 1}\n")
                else:
                    f.write(f"f {p0 + 1} {p1 + 1} {p2 + 1}\n")
