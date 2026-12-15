"""World AABB of two glTF files (node matrices applied). Usage: bounds_compare.py A.gltf B.gltf"""
import json, os, struct, sys
def bounds(path):
    g = json.load(open(path)); d = os.path.dirname(path)
    buf = open(os.path.join(d, g["buffers"][0]["uri"]), "rb").read()
    lo, hi = [1e30] * 3, [-1e30] * 3
    def walk(ni, M):
        n = g["nodes"][ni]; m = n.get("matrix", [1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1])
        W = [sum(M[k*4+r] * m[c*4+k] for k in range(4)) for c in range(4) for r in range(4)]
        if "mesh" in n:
            for p in g["meshes"][n["mesh"]]["primitives"]:
                a = g["accessors"][p["attributes"]["POSITION"]]; v = g["bufferViews"][a["bufferView"]]
                for i in range(a["count"]):
                    x, y, z = struct.unpack_from("<3f", buf, v["byteOffset"] + 12 * i)
                    w = [W[0]*x + W[4]*y + W[8]*z + W[12], W[1]*x + W[5]*y + W[9]*z + W[13], W[2]*x + W[6]*y + W[10]*z + W[14]]
                    for j in range(3): lo[j] = min(lo[j], w[j]); hi[j] = max(hi[j], w[j])
        for c in n.get("children", []): walk(c, W)
    for r in g["scenes"][0]["nodes"]: walk(r, [1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1])
    return lo, hi
for p in sys.argv[1:3]:
    lo, hi = bounds(p); print(os.path.basename(p), "min", [round(x, 1) for x in lo], "max", [round(x, 1) for x in hi])
