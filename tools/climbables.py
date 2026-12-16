#!/usr/bin/env python3
"""Climbable level features for the gameplay port (Phase 3.2): ladders, columns, horizontal bars, ropes.

How the game marks them:
  - collision game material custom bits (tools/collision.py, primitive extras game_material.bits):
      0x8 = ladder (Prince_ActKitLadder), 0x2 = column / vertical pole (ActKitColumn),
      0x80000 and 0x4 = horizontal bar (trapeze, swing pole; ActKitSwingPole);
    each flagged primitive is split into connected triangle groups, a group becomes one feature when its shape
    fits (vertical: footprint <= 1.2 m, height >= 1.5 m; bar: length >= 0.8 m, section <= 0.4 m);
  - ropes (ActKitRope) are skinned objects named *Corde* / *Rope* in the level glTF, drawn static: the node is the
    lower end (the end knot "fincorde" sits 0.9 m above it), the mesh goes up by its height to the anchor.
Output: extracted/gameplay/<world>_climb.json {"world", "axes", "features": [{kind, name, a, b, radius}]}
  a = bottom / one end, b = top / other end, Jade world metres (Z up).

Usage: climbables.py [WORLD ...]   (default: all worlds with a collision glTF)
"""
import glob
import json
import math
import os
import re
import struct
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COMP = {5121: "B", 5123: "H", 5125: "I", 5126: "f"}
NCOMP = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}
CLASSES = [(0x8, "ladder"), (0x2, "column"), (0x80000 | 0x4, "bar")]


class Gltf:
    def __init__(self, path):
        self.g = json.load(open(path))
        self.bin = open(os.path.join(os.path.dirname(path), self.g["buffers"][0]["uri"]), "rb").read()

    def acc(self, i):
        a = self.g["accessors"][i]
        v = self.g["bufferViews"][a["bufferView"]]
        n, c = NCOMP[a["type"]], COMP[a["componentType"]]
        o = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        flat = struct.unpack_from(f"<{a['count'] * n}{c}", self.bin, o)
        return flat if n == 1 else [flat[k:k + n] for k in range(0, len(flat), n)]


def xform(m, p):  # column-major 4x4
    if not m:
        return p
    return tuple(m[r] * p[0] + m[4 + r] * p[1] + m[8 + r] * p[2] + m[12 + r] for r in range(3))


def jade(p):  # glTF Y-up -> Jade Z-up
    return (p[0], -p[2], p[1])


def components(idx):
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for t in range(0, len(idx), 3):
        a, b, c = idx[t:t + 3]
        ra, rb, rc = find(a), find(b), find(c)
        parent[rb] = ra
        parent[find(rc)] = ra
    groups = {}
    for v in parent:
        groups.setdefault(find(v), []).append(v)
    return list(groups.values())


def principal(pts):
    n = len(pts)
    c = [sum(p[i] for p in pts) / n for i in range(3)]
    cov = [[sum((p[i] - c[i]) * (p[j] - c[j]) for p in pts) / n for j in range(3)] for i in range(3)]
    v = [1.0, 0.7, 0.3]
    for _ in range(50):
        w = [sum(cov[i][j] * v[j] for j in range(3)) for i in range(3)]
        ln = math.sqrt(sum(x * x for x in w)) or 1.0
        v = [x / ln for x in w]
    return c, v


def shape(pts, kind):
    xs, ys, zs = zip(*pts)
    if kind in ("ladder", "column"):
        w = max(max(xs) - min(xs), max(ys) - min(ys))
        h = max(zs) - min(zs)
        if w > 1.2 or h < 1.5 or h < 2 * w:
            return None
        cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
        return (cx, cy, min(zs)), (cx, cy, max(zs)), w / 2
    c, ax = principal(pts)
    proj = [sum((p[i] - c[i]) * ax[i] for i in range(3)) for p in pts]
    lo, hi = min(proj), max(proj)
    sec = max(math.sqrt(max(sum((p[i] - c[i] - pr * ax[i]) ** 2 for i in range(3)), 0)) for p, pr in zip(pts, proj))
    if hi - lo < 0.8 or sec > 0.4 or abs(ax[2]) > 0.5:  # bars are roughly horizontal
        return None
    return tuple(c[i] + lo * ax[i] for i in range(3)), tuple(c[i] + hi * ax[i] for i in range(3)), sec


def collision_features(world):
    p = os.path.join(REPO, "extracted", "collision", world + ".gltf")
    if not os.path.exists(p):
        return []
    gl = Gltf(p)
    out, seen = [], set()
    for node in gl.g["nodes"]:
        if "mesh" not in node or not node["name"].startswith("UCX_"):
            continue
        m = node.get("matrix")
        for pr in gl.g["meshes"][node["mesh"]]["primitives"]:
            bits = pr.get("extras", {}).get("game_material", {}).get("bits") or 0
            kind = next((k for b, k in CLASSES if bits & b), None)
            if not kind:
                continue
            pos = gl.acc(pr["attributes"]["POSITION"])
            for grp in components(gl.acc(pr["indices"])):
                pts = [jade(xform(m, pos[i])) for i in grp]
                s = shape(pts, kind)
                if not s:
                    continue
                a, b, r = s
                key = (kind,) + tuple(round(x, 1) for x in a + b)
                if key in seen:
                    continue
                seen.add(key)
                out.append({"kind": kind, "name": node["name"][4:], "a": [round(x, 3) for x in a],
                            "b": [round(x, 3) for x in b], "radius": round(r, 3)})
    return out


def rope_features(world):
    p = os.path.join(REPO, "extracted", "gltf", world + ".gltf")
    if not os.path.exists(p):
        return []
    g = json.load(open(p))
    out = []
    for node in g["nodes"]:
        nm = node["name"]
        if "mesh" not in node or not re.search(r"(?i)(corde|rope)[_\d]*\.gao$", nm) or "fin" in nm.lower():
            continue
        h = max(g["accessors"][pr["attributes"]["POSITION"]]["max"][1] for pr in g["meshes"][node["mesh"]]["primitives"])
        low = jade(xform(node.get("matrix"), (0, 0, 0)))
        out.append({"kind": "rope", "name": nm[:-4], "a": [round(x, 3) for x in low],
                    "b": [round(low[0], 3), round(low[1], 3), round(low[2] + h, 3)], "radius": 0.05})
    return out


def main(argv):
    worlds = argv or sorted(os.path.basename(f)[:-5] for f in glob.glob(os.path.join(REPO, "extracted/collision/*.gltf")))
    total = {}
    for w in worlds:
        feats = collision_features(w) + rope_features(w)
        if not feats:
            continue
        with open(os.path.join(REPO, "extracted", "gameplay", w + "_climb.json"), "w") as f:
            json.dump({"world": w, "axes": "Jade Z-up world metres; a = bottom / end, b = top / end", "features": feats},
                      f, indent=1)
        for x in feats:
            total[x["kind"]] = total.get(x["kind"], 0) + 1
    print("climbables:", ", ".join(f"{k} {v}" for k, v in sorted(total.items())))


if __name__ == "__main__":
    main(sys.argv[1:])
