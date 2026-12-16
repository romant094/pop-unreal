#!/usr/bin/env python3
"""Trap timings from the AI instance variables of the trap objects (AI model IO_Traps 08000399).

Instance vars record (.gao -> AI instance (model, vars key) -> vars): u32 value block size, u32 descriptor bytes,
descriptors of 12 bytes (u32 offset in the value block, u32 count, u32 type: 0x21 int, 0x22 float, 0x2d object
reference), then the value block (preceded by its size). Each trap stores only the variables set for it in the
editor, so the list differs per trap. Reading by trap type (13 RotClaw, 12 WallBlade, 6 ScieMur ...):
  - the last float (after the object reference) is the cycle time in seconds (WallBlade 1.5, saws 6.0, rotating
    claws 8.0 / 6.5 / 3.0, spiked poles 10.5 / 8.0, jaws 2.5); 0 = default;
  - a float present only on some traps of a row (WallBlade02 1.8, ScieMur01 3.0, Hacksaw 3.5 ...) is the start delay
    that puts traps of a row out of step (values shared by all traps of a type are type settings, not a delay).
Output: extracted/gameplay/_trap_timings.json {object name: {"period": s, "phase": s, "values": [...]}}.

Usage: trap_timings.py [UNPACKED_ROOT]   (default extracted/prince)
"""
import collections
import glob
import json
import os
import re
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ai_dump import models  # noqa: E402
from jade import Index  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRAP_MODEL = 0x08000399


def values(vs):
    _, db = struct.unpack_from("<II", vs, 0)
    n = db // 12
    desc = [struct.unpack_from("<III", vs, 8 + 12 * i) for i in range(n)]
    buf = vs[8 + db:]
    vals = b""
    for o in range(0, len(buf) - 3, 4):  # the value block follows its size (4 * n)
        if struct.unpack_from("<I", buf, o)[0] == 4 * n and len(buf) - o - 4 >= 4 * n:
            vals = buf[o + 4:o + 4 + 4 * n]
            break
    out = []
    for off, _, t in desc:
        v = vals[off:off + 4]
        if len(v) < 4:
            continue
        t &= 0xFF
        out.append(("f", round(struct.unpack("<f", v)[0], 3)) if t == 0x22 else
                   ("ref", struct.unpack("<I", v)[0]) if t == 0x2D else ("i", struct.unpack("<i", v)[0]))
    return out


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

    traps = {}
    for f in sorted(glob.glob(os.path.join(REPO, "extracted", "gameplay", "*.json"))):
        if os.path.basename(f).startswith("_") or f.endswith(("_models.json", "_climb.json")):
            continue
        for o in json.load(open(f))["objects"]:
            r = instance(int(o["key"], 16)) if o["model"] == "IO" else None
            if r and r[0] == TRAP_MODEL and r[1] in ix.loc and o["name"] not in traps:
                traps[o["name"]] = values(ix.get(r[1]))
    # trap type = name without the trailing index; floats on (nearly) all traps of a type are type settings
    by_type = collections.defaultdict(list)
    for name, vals in traps.items():
        kind = re.sub(r"^.*?_(TRP|OBJ|TEC)_", "", name)  # without the world / room prefix
        by_type[re.sub(r"[_\d]+$", "", kind)].append(name)
    rows = collections.defaultdict(list)  # traps of one row / room: the name without its index
    for name in traps:
        rows[re.sub(r"[_\d]+$", "", name)].append(name)
    out = {}
    for typ, names in by_type.items():
        common = collections.Counter(v for n in names for v in set(x[1] for x in traps[n] if x[0] == "f"))
        base = {v for v, c in common.items() if c >= 0.8 * len(names) and len(names) > 1}
        for n in names:
            vals = traps[n]
            fl = [x[1] for x in vals if x[0] == "f"]
            period = vals[-1][1] if vals and vals[-1][0] == "f" and vals[-1][1] >= 0.5 else 0.0
            row = rows[re.sub(r"[_\d]+$", "", n)]
            same = set.intersection(*[set(x[1] for x in traps[r] if x[0] == "f") for r in row]) if len(row) > 1 else set()
            extra = [v for v in (fl[:-1] if period else fl) if v not in base and v not in same and v >= 0.1]
            out[n] = {"period": period, "phase": max(extra) if extra else 0.0,
                      "values": [x[1] if x[0] != "ref" else f"ref:{x[1]:08x}" for x in vals]}
    json.dump(out, open(os.path.join(REPO, "extracted", "gameplay", "_trap_timings.json"), "w"), indent=1)
    print(f"traps {len(out)}, with period {sum(1 for v in out.values() if v['period'])}, "
          f"with start delay {sum(1 for v in out.values() if v['phase'])}")


if __name__ == "__main__":
    main(sys.argv[1:])
