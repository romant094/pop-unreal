"""Tiny software rasterizer for previews: flat-shaded triangles to PNG, stdlib only.

render(triangles, out_png, size, yaw, pitch)
  triangles: list of ((x,y,z),(x,y,z),(x,y,z)[, (r,g,b)]) in any units.
Uses a z-buffer and Lambert shading from a fixed light; Jade uses Z-up.
"""
import math

from imgcodec import write_png


def render(tris, path, size=512, yaw=35.0, pitch=25.0, bg=(40, 40, 48), cull=0):
    """cull: 0 = draw both sides, +1/-1 = drop triangles whose screen winding has that opposite sign."""
    if not tris:
        raise ValueError("no triangles")
    cy, sy = math.cos(math.radians(yaw)), math.sin(math.radians(yaw))
    cp, sp = math.cos(math.radians(pitch)), math.sin(math.radians(pitch))

    def view(p):
        x, y, z = p  # Z-up world -> camera: rotate around Z (yaw), then tilt (pitch)
        x1 = x * cy - y * sy
        y1 = x * sy + y * cy
        return (x1, z * cp - y1 * sp, -(y1 * cp + z * sp))  # screen x, screen y, depth (camera above)

    vt = []
    for t in tris:
        a, b, c = view(t[0]), view(t[1]), view(t[2])
        vt.append((a, b, c, t[3] if len(t) > 3 else (200, 190, 170)))
    xs = sorted(p[0] for t in vt for p in t[:3])
    ys = sorted(p[1] for t in vt for p in t[:3])
    lo, hi = int(len(xs) * 0.01), max(0, int(len(xs) * 0.99) - 1)  # robust framing
    minx, maxx, miny, maxy = xs[lo], xs[hi], ys[lo], ys[hi]
    scale = (size - 8) / max(maxx - minx, maxy - miny, 1e-9)
    ox = (size - (maxx - minx) * scale) / 2
    oy = (size - (maxy - miny) * scale) / 2
    zbuf = [float("inf")] * (size * size)
    img = bytearray(bytes(bg) + b"\xff") * (size * size)
    light = (0.4, 0.5, 0.77)
    for a, b, c, col in vt:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        shade = 0.35 + 0.65 * abs(nx * light[0] + ny * light[1] - nz * light[2]) / ln
        rgb = bytes(min(255, int(ch * shade)) for ch in col) + b"\xff"
        P = [((p[0] - minx) * scale + ox, size - ((p[1] - miny) * scale + oy), p[2]) for p in (a, b, c)]
        x0 = max(0, int(min(p[0] for p in P)))
        x1 = min(size - 1, int(max(p[0] for p in P)) + 1)
        y0 = max(0, int(min(p[1] for p in P)))
        y1 = min(size - 1, int(max(p[1] for p in P)) + 1)
        (ax, ay, az), (bx, by, bz), (cx, cy2, cz) = P
        den = (by - cy2) * (ax - cx) + (cx - bx) * (ay - cy2)
        if abs(den) < 1e-12:
            continue
        if cull and den * cull < 0:  # back face (Jade winding: CCW = front)
            continue
        for y in range(y0, y1 + 1):
            for x in range(x0, x1 + 1):
                w0 = ((by - cy2) * (x - cx) + (cx - bx) * (y - cy2)) / den
                w1 = ((cy2 - ay) * (x - cx) + (ax - cx) * (y - cy2)) / den
                w2 = 1 - w0 - w1
                if w0 < 0 or w1 < 0 or w2 < 0:
                    continue
                z = w0 * az + w1 * bz + w2 * cz
                i = y * size + x
                if z < zbuf[i]:
                    zbuf[i] = z
                    img[i * 4:i * 4 + 4] = rgb
    write_png(path, size, size, img)
