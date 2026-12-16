#!/usr/bin/env python3
"""Cut-scene cameras (CAMCUT objects) from the game data -> extracted/gameplay/<world>_cams.json.

CAMCUT objects run the AI model Cam_Zone (b60024e9), which only registers them with the global Cam_Manager; the
shot itself is in the instance variables (record layout: tools/trap_timings.py): object references (type 0x28)
to the camera .gao itself and, for many shots, to a "<name>_Target" .gao, plus a last float = shot length in
seconds (fountains 1.7, rampart break 1.5); without one, the CAMCUTMAN manager's last float (e.g. 4.0). The view direction of a Jade camera is its local -J axis with K up
(checked against the shots that have a target: the direction to the target is -J); with a target the camera looks
at the target.
Output per camera: name, position (Jade metres), look (unit vector, Jade axes), up, target (or null), duration.

Usage: cut_cameras.py [UNPACKED_ROOT]   (default extracted/prince)
"""
import glob
import json
import math
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ai_dump import models  # noqa: E402
from jade import Index  # noqa: E402
from level import gao_info  # noqa: E402
from trap_timings import values  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def norm(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [round(x / n, 4) for x in v]


def main(argv):
    ix = Index(argv[0] if argv else os.path.join(REPO, "extracted", "prince"))
    mods = models(ix)

    def instance(key):
        g = ix.get(key)
        for j in range(20, len(g) - 3):
            v = struct.unpack_from("<I", g, j)[0]
            d = ix.get(v) if v in ix.loc else None
            if d is not None and len(d) == 8 and struct.unpack_from("<I", d)[0] in mods:
                return struct.unpack("<II", d)
        return None

    total = with_target = 0
    for f in sorted(glob.glob(os.path.join(REPO, "extracted", "gameplay", "*.json"))):
        base = os.path.basename(f)[:-5]
        if base.startswith("_") or base.endswith(("_models", "_climb", "_cams")):
            continue
        cams = []
        objects = json.load(open(f))["objects"]
        # CAMCUTMAN managers (Cam_InsertManager): their last float, if any, is how long they show their shots
        man_dur = {}
        for o in objects:
            if "CAMCUTMAN" in o["name"] and o["model"] == "Cam":
                r = instance(int(o["key"], 16))
                if r and r[1] in ix.loc:
                    fl = [v for t, v in values(ix.get(r[1])) if t == "f" and 0.3 <= v <= 30]
                    if fl:
                        for l in o["links"]:
                            man_dur[l] = fl[-1]
        for o in objects:
            if "CAMCUT" not in o["name"] or "CAMCUTMAN" in o["name"] or o["model"] != "Cam":
                continue
            info = gao_info(ix, ix.get(int(o["key"], 16)))
            r = instance(int(o["key"], 16))
            if not info or not r or r[1] not in ix.loc:
                continue
            vals = values(ix.get(r[1]))
            m = info["matrix"]
            pos = m[12:15]
            target = None
            for t, v in vals:
                if t != "i":
                    continue
                k = v & 0xFFFFFFFF
                if k in ix.loc and ix.get(k)[:4] == b".gao":
                    ti = gao_info(ix, ix.get(k))
                    if ti and "target" in ti["name"].lower():
                        target = [round(x, 3) for x in ti["matrix"][12:15]]
            look = norm([target[i] - pos[i] for i in range(3)]) if target else norm([-m[4], -m[5], -m[6]])
            dur = vals[-1][1] if vals and vals[-1][0] == "f" and 0.3 <= vals[-1][1] <= 30 else man_dur.get(o["name"], 2.0)
            cams.append({"name": o["name"], "position": [round(x, 3) for x in pos], "look": look,
                         "up": norm(m[8:11]), "target": target, "duration": dur})
            total += 1
            with_target += target is not None
        if cams:
            json.dump({"world": base, "axes": "Jade Z-up metres", "cameras": cams},
                      open(os.path.join(REPO, "extracted", "gameplay", base + "_cams.json"), "w"), indent=1)
    print(f"cut cameras {total}, with target {with_target}")


if __name__ == "__main__":
    main(sys.argv[1:])
