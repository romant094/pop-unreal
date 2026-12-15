#!/usr/bin/env python3
"""Gameplay objects per world: every .gao that has an AI instance (doors, levers, traps, triggers, cameras, enemies ...),
with its AI model name, transform and links to other objects. Stdlib only.

Sources (see docs/scripts.md): .gao -> AI instance (8 bytes: model key, vars key); the model name comes from the AI
dump index (extracted/ai/dump/_index.json); the instance vars record holds per-object variable values, among them
references to other objects (u32 values that are .gao keys) -- e.g. the door a lever opens, the waypoints of a guard.
Output: OUT_DIR/<world>.json {"world", "axes", "objects": [{name, key, model, position (Jade Z-up m), matrix
(Jade rows I,J,K,T), has_visual, links: [names]}]}, OUT_DIR/_models.json: model -> {objects, worlds, examples}.
Usage: gameplay_objects.py UNPACKED_ROOT AI_DUMP_DIR OUT_DIR
"""
import collections
import glob
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ai_dump import models  # noqa: E402
from jade import Index, parse_file  # noqa: E402
from level import gao_info  # noqa: E402


def main():
    root, dump, out = sys.argv[1:4]
    ix = Index(root)
    names = {int(v["key"], 16): k.rsplit("_", 1)[0] for k, v in json.load(open(os.path.join(dump, "_index.json"))).items()}
    mods = models(ix)
    inst = {}
    for k in ix.loc:
        d = ix.get(k)
        if d is not None and len(d) == 8 and struct.unpack_from("<I", d)[0] in mods:
            inst[k] = struct.unpack("<II", d)
    gao_name = {}
    for k in ix.loc:
        d = ix.get(k)
        if d is not None and d[:4] == b".gao" and len(d) > 24:
            nl = struct.unpack_from("<I", d, 16)[0]
            gao_name[k] = d[20:20 + nl].split(b"\0")[0].decode("latin-1").rsplit(".gao", 1)[0]
    os.makedirs(out, exist_ok=True)
    summary = {}
    tot = collections.Counter()
    for w in sorted(glob.glob(os.path.join(root, "Bin", "*_wow_*.bin"))):
        base = os.path.basename(w).split("_wow_")[0]
        data, recs, _ = parse_file(w)
        objs, seen = [], set()
        for key, off, size in recs:
            if key in seen or data[off:off + 4] != b".gao":
                continue
            seen.add(key)
            g = ix.get(key) if size == 0 else data[off:off + size]
            ins = next((v for j in range(20, len(g) - 3) if (v := struct.unpack_from("<I", g, j)[0]) in inst), None)
            if ins is None:
                continue
            m, vk = inst[ins]
            vars_ = ix.get(vk) if vk in ix.loc else b""
            links = []
            for j in range(0, len(vars_) - 3, 4):
                v = struct.unpack_from("<I", vars_, j)[0]
                if v in gao_name and v != key and gao_name[v] not in links:
                    links.append(gao_name[v])
            info = gao_info(ix, g)
            mname = names.get(m, f"model_{m:08x}")
            objs.append({"name": gao_name.get(key, f"gao_{key:08x}"), "key": f"{key:08x}", "model": mname,
                         "position": [round(x, 3) for x in info["matrix"][12:15]] if info else None,
                         "matrix": [round(x, 5) for x in info["matrix"][:12]] if info else None,
                         "has_visual": bool(info and info["geo"]), "links": links})
            e = summary.setdefault(mname, {"objects": 0, "worlds": [], "examples": []})
            e["objects"] += 1
            if base not in e["worlds"]:
                e["worlds"].append(base)
            if len(e["examples"]) < 5:
                e["examples"].append(objs[-1]["name"])
        if objs:
            tot["worlds"] += 1
            tot["objects"] += len(objs)
            tot["links"] += sum(len(o["links"]) for o in objs)
            json.dump({"world": base, "axes": "position: Jade Z-up metres; matrix: Jade rows I,J,K,T", "objects": objs},
                      open(os.path.join(out, base + ".json"), "w"), indent=1)
    json.dump(dict(sorted(summary.items(), key=lambda kv: -kv[1]["objects"])), open(os.path.join(out, "_models.json"), "w"), indent=1)
    print(f"worlds {tot['worlds']}, objects with AI {tot['objects']}, links {tot['links']}, models {len(summary)}")


if __name__ == "__main__":
    main()
