#!/usr/bin/env python3
"""Root motion per animation clip of a character glTF: duration, displacement of the root node (glTF Y-up metres:
x, y up, z), max height gain. Prints clips grouped by a coarse class (stationary / forward / vertical / lateral ...).
Usage: clip_motion.py CHARACTER.gltf [--csv OUT]"""
import json, math, os, struct, sys
g = json.load(open(sys.argv[1])); b = open(os.path.join(os.path.dirname(sys.argv[1]), g["buffers"][0]["uri"]), "rb").read()
def acc(i):
    a = g["accessors"][i]; v = g["bufferViews"][a["bufferView"]]; n = {"SCALAR": 1, "VEC3": 3, "VEC4": 4}[a["type"]]
    o = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    return [struct.unpack_from(f"<{n}f", b, o + 4 * n * k) for k in range(a["count"])]
root = g["scenes"][0]["nodes"][0]
rows = []
for an in g["animations"]:
    dur = 0; tr = None
    for ch in an["channels"]:
        s = an["samplers"][ch["sampler"]]
        dur = max(dur, acc(s["input"])[-1][0])
        if ch["target"]["node"] == root and ch["target"]["path"] == "translation":
            tr = acc(s["output"])
    if tr:
        d = [tr[-1][i] - tr[0][i] for i in range(3)]; up = max(p[1] for p in tr) - tr[0][1]
    else:
        d = [0, 0, 0]; up = 0
    rows.append((an["name"], round(dur, 2), [round(x, 2) for x in d], round(up, 2)))
def cls(r):
    n, dur, (x, y, z), up = r
    h = math.hypot(x, z)
    if up > 1.2 and h < 1.0: return "vertical_up"
    if y < -1.0: return "drop"
    if h < 0.15 and up < 0.2: return "stationary"
    if up > 0.6: return "jump_arc"
    return "horizontal"
groups = {}
for r in rows: groups.setdefault(cls(r), []).append(r)
for k, v in groups.items():
    print(f"{k}: {len(v)}")
    for r in v[:12 if k != "horizontal" else 6]: print("  ", r)
if "--csv" in sys.argv:
    with open(sys.argv[sys.argv.index("--csv") + 1], "w") as f:
        for r in rows: f.write(f"{r[0]},{r[1]},{r[2][0]},{r[2][1]},{r[2][2]},{r[3]},{cls(r)}\n")
