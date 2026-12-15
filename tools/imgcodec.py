"""Minimal image codecs, stdlib only: PNG writer and DXT1/DXT3/DXT5 decoders.

All decoders return a bytearray of RGBA8 pixels, row-major, top row first.
"""
import struct
import zlib


def write_png(path, width, height, rgba):
    if len(rgba) != width * height * 4:
        raise ValueError(f"rgba size {len(rgba)} != {width}x{height}x4")
    stride = width * 4
    raw = bytearray()
    for y in range(height):
        raw.append(0)  # filter: none
        raw += rgba[y * stride:(y + 1) * stride]

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(bytes(raw), 6)))
        f.write(chunk(b"IEND", b""))


def _rgb565(c):
    r = (c >> 11) & 31
    g = (c >> 5) & 63
    b = c & 31
    return (r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)


def _color_block(src, off, out, w, x0, y0, h, alpha_from_color):
    c0, c1, bits = struct.unpack_from("<HHI", src, off)
    p0 = _rgb565(c0)
    p1 = _rgb565(c1)
    if c0 > c1 or not alpha_from_color:
        pal = [p0 + (255,), p1 + (255,),
               tuple((2 * a + b) // 3 for a, b in zip(p0, p1)) + (255,),
               tuple((a + 2 * b) // 3 for a, b in zip(p0, p1)) + (255,)]
    else:
        pal = [p0 + (255,), p1 + (255,),
               tuple((a + b) // 2 for a, b in zip(p0, p1)) + (255,),
               (0, 0, 0, 0)]
    for py in range(4):
        y = y0 + py
        if y >= h:
            break
        for px in range(4):
            x = x0 + px
            if x >= w:
                continue
            i = (y * w + x) * 4
            out[i:i + 4] = bytes(pal[(bits >> (2 * (py * 4 + px))) & 3])


def dxt_size(w, h, fmt):
    bw = max(1, (w + 3) // 4)
    bh = max(1, (h + 3) // 4)
    return bw * bh * (8 if fmt == 1 else 16)


def decode_dxt(src, w, h, fmt):
    """fmt: 1 = DXT1, 3 = DXT3, 5 = DXT5."""
    out = bytearray(w * h * 4)
    bsize = 8 if fmt == 1 else 16
    off = 0
    for by in range(0, h, 4):
        for bx in range(0, w, 4):
            if fmt == 1:
                _color_block(src, off, out, w, bx, by, h, True)
            else:
                _color_block(src, off + 8, out, w, bx, by, h, False)
                if fmt == 3:
                    a = int.from_bytes(src[off:off + 8], "little")
                    alphas = [((a >> (4 * i)) & 15) * 17 for i in range(16)]
                else:
                    a0, a1 = src[off], src[off + 1]
                    bits = int.from_bytes(src[off + 2:off + 8], "little")
                    if a0 > a1:
                        tab = [a0, a1] + [((7 - i) * a0 + i * a1) // 7 for i in range(1, 7)]
                    else:
                        tab = [a0, a1] + [((5 - i) * a0 + i * a1) // 5 for i in range(1, 5)] + [0, 255]
                    alphas = [tab[(bits >> (3 * i)) & 7] for i in range(16)]
                for i in range(16):
                    x = bx + (i & 3)
                    y = by + (i >> 2)
                    if x < w and y < h:
                        out[(y * w + x) * 4 + 3] = alphas[i]
            off += bsize
    return out


def decode_indexed(src, w, h, palette_rgba, bits=8, high_first=False):
    """palette_rgba: list of (r, g, b, a). bits: 8 or 4 (low nibble first unless high_first)."""
    out = bytearray(w * h * 4)
    n = w * h
    for i in range(n):
        if bits == 8:
            idx = src[i]
        else:
            b = src[i >> 1]
            first, second = ((b >> 4), (b & 15)) if high_first else ((b & 15), (b >> 4))
            idx = first if (i & 1) == 0 else second
        out[i * 4:i * 4 + 4] = bytes(palette_rgba[idx])
    return out


def read_png_rgba(path):
    """Read PNGs written by write_png (8-bit RGBA, any filter). Returns (w, h, bytearray)."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("not a PNG")
    p = 8
    idat = b""
    w = h = 0
    while p < len(data):
        n = struct.unpack_from(">I", data, p)[0]
        tag = data[p + 4:p + 8]
        body = data[p + 8:p + 8 + n]
        if tag == b"IHDR":
            w, h, bd, ct = struct.unpack_from(">IIBB", body)
            if (bd, ct) != (8, 6):
                raise ValueError("only RGBA8 supported")
        elif tag == b"IDAT":
            idat += body
        p += 12 + n
    raw = zlib.decompress(idat)
    stride = w * 4
    out = bytearray(h * stride)
    prev = bytearray(stride)
    for y in range(h):
        ft = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - 4] if i >= 4 else 0
            b = prev[i]
            c = prev[i - 4] if i >= 4 else 0
            if ft == 1:
                line[i] = (line[i] + a) & 255
            elif ft == 2:
                line[i] = (line[i] + b) & 255
            elif ft == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif ft == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        out[y * stride:(y + 1) * stride] = line
        prev = line
    return w, h, out


def average_rgb(rgba, step=7):
    n = r = g = b = 0
    for i in range(0, len(rgba), 4 * step):
        if rgba[i + 3] < 32:
            continue
        r += rgba[i]
        g += rgba[i + 1]
        b += rgba[i + 2]
        n += 1
    return (r // n, g // n, b // n) if n else (128, 128, 128)
