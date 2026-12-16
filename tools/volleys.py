#!/usr/bin/env python3
"""Scripted volleys (AI model PR01_060_ArrowsHail, 32002bc9: 0101_Entree_TEC_ShootBoulet_00..03) -> _volleys.json.

The AI keeps a pool of 5 copies of a projectile template, fires one every 1 / rate seconds at a spot around its
target object (4 offset patterns x a spread), the projectile starting from the source side at a given distance and
flying in (launch call with 10.0 and 4.5). Instance variables per shooter (record layout: tools/trap_timings.py),
in their order: rate (shots/s), the shooter itself, 1, the target object, distance (m), the projectile template,
a reference, then floats (the small one, 0-4, is the spread; 30 / 40 are not identified).
Output: extracted/gameplay/_volleys.json {shooter: {rate, source, target (Jade m), distance, spread, template}}.

Usage: volleys.py [UNPACKED_ROOT]
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ai_dump import models  # noqa: E402
from jade import Index  # noqa: E402
from level import gao_info  # noqa: E402
from trap_timings import values  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODEL = 0x32002BC9


def main(argv):
    ix = Index(argv[0] if argv else os.path.join(REPO, "extracted", "prince"))
    mods = models(ix)
    out = {}
    for k in ix.loc:
        d = ix.get(k)
        if d is None or d[:4] != b".gao":
            continue
        ins = None
        for j in range(20, len(d) - 3):
            v = struct.unpack_from("<I", d, j)[0]
            r = ix.get(v) if v and v in ix.loc else None
            if r is not None and len(r) == 8 and struct.unpack_from("<I", r)[0] in mods:
                ins = struct.unpack("<II", r)
                break
        if not ins or ins[0] != MODEL or ins[1] not in ix.loc:
            continue
        info = gao_info(ix, d)
        vals = values(ix.get(ins[1]))
        refs = [v & 0xFFFFFFFF for t, v in vals if t == "i" and (v & 0xFFFFFFFF) in ix.loc]
        gaos = [gao_info(ix, ix.get(r)) for r in refs if ix.get(r)[:4] == b".gao"]
        target = next((g for g in gaos if g and "target" in g["name"].lower()), None)
        template = next((g["name"].rsplit(".gao", 1)[0] for g in gaos if g and g["name"].startswith("ScriptEvent_")), None)
        floats = [v for t, v in vals if t == "f"]
        out[info["name"].rsplit(".gao", 1)[0]] = {
            "rate": floats[0], "distance": floats[1] if len(floats) > 1 else 0.0,
            "spread": next((f for f in floats[2:] if f <= 4.0), 0.0),
            "source": [round(x, 3) for x in info["matrix"][12:15]],
            "target": [round(x, 3) for x in target["matrix"][12:15]] if target else None,
            "template": template, "values": [v if t != "ref" else f"ref:{v:08x}" for t, v in vals]}
    json.dump(out, open(os.path.join(REPO, "extracted", "gameplay", "_volleys.json"), "w"), indent=1)
    for n, v in sorted(out.items()):
        print(n, {k: v[k] for k in ("rate", "distance", "spread", "template")}, "target", v["target"])


if __name__ == "__main__":
    main(sys.argv[1:])
