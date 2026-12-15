#!/usr/bin/env python3
"""Map sounds to objects: which Dare sound (bank event / resource id) belongs to which object, per world. Stdlib only.

How sounds are referenced (found with tools/research/ai_var_sounds.py, see docs/scripts.md):
  object .gao -> AI instance (8 bytes: model key, vars key); the instance vars record holds per-object variable
  values, sound variables are keys 0xF0000000 | Dare id (low 24 bits = bank section1 event id or section2
  resource id). AI functions (.ofc) of the model can also hold such keys (GetSound nodes) - model-level sounds.
Output:
  OUT_DIR/<world>.json: objects with sounds: name, jade key, position (Jade Z-up), instance sounds, model sounds
  OUT_DIR/_sounds.json: dare id -> {bank, kind (event/resource), wav (if a resource was extracted), worlds, objects}
Usage: sound_map.py UNPACKED_ROOT BANK_DIR WAV_DIR OUT_DIR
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


def bank_ids(bank_dir):
    out = {}
    for root, _, files in os.walk(bank_dir):
        for fn in files:
            if not fn.endswith(".sb0"):
                continue
            d = open(os.path.join(root, fn), "rb").read()
            ver, n1, n2 = struct.unpack_from("<3I", d, 0)
            if ver not in (0xA0002, 0xA0004):
                continue
            bank = os.path.splitext(fn)[0]
            for i in range(n1):
                out.setdefault(struct.unpack_from("<I", d, 0x1c + i * 0x64)[0], (bank, "event"))
            for i in range(n2):
                out.setdefault(struct.unpack_from("<I", d, 0x1c + n1 * 0x64 + i * 0x80)[0], (bank, "resource"))
    return out


def sound_keys(d, ids):
    out = []
    for j in range(0, len(d) - 3):
        v = struct.unpack_from("<I", d, j)[0]
        if v >> 24 == 0xF0 and (v & 0xFFFFFF) in ids and (v & 0xFFFFFF) not in out:
            out.append(v & 0xFFFFFF)
    return out


def main():
    root, bank_dir, wav_dir, out = sys.argv[1:5]
    ix = Index(root)
    ids = bank_ids(bank_dir)
    wavs = {}
    try:
        for s in json.load(open(os.path.join(wav_dir, "_sounds.json"))):
            if s.get("wav"):
                wavs[s["id"]] = s["wav"]
    except OSError:
        pass
    mods = models(ix)
    inst = {k: struct.unpack("<II", ix.get(k)) for k in ix.loc
            if len(ix.get(k)) == 8 and struct.unpack_from("<I", ix.get(k))[0] in mods}
    model_snd = {m: sorted({s for key, t in p if t == ".ofc" and key in ix.loc for s in sound_keys(ix.get(key), ids)})
                 for m, p in mods.items()}
    os.makedirs(out, exist_ok=True)
    index = {}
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
            ins = None
            for j in range(20, len(g) - 3):
                v = struct.unpack_from("<I", g, j)[0]
                if v in inst:
                    ins = v
                    break
            if ins is None:
                continue
            m, vk = inst[ins]
            isnd = sound_keys(ix.get(vk), ids) if vk in ix.loc else []
            msnd = model_snd.get(m, [])
            if not isnd and not msnd:
                continue
            info = gao_info(ix, g)
            name = (info["name"] if info else f"gao_{key:08x}").rsplit(".gao", 1)[0]
            pos = [round(x, 3) for x in info["matrix"][12:15]] if info else None
            objs.append({"object": name, "jade_key": f"{key:08x}", "position": pos, "model": f"{m:08x}",
                         "sounds": [f"{s:08x}" for s in isnd], "model_sounds": [f"{s:08x}" for s in msnd]})
            for s, kind in [(s, "instance") for s in isnd] + [(s, "model") for s in msnd]:
                e = index.setdefault(f"{s:08x}", {"bank": ids[s][0], "kind": ids[s][1], "wav": wavs.get(s) if ids[s][1] == "resource" else None,
                                                  "worlds": [], "objects": []})
                if base not in e["worlds"]:
                    e["worlds"].append(base)
                if kind == "instance" and len(e["objects"]) < 40 and name not in e["objects"]:
                    e["objects"].append(name)
        if objs:
            tot["worlds"] += 1
            tot["objects"] += len(objs)
            json.dump({"world": base, "axes": "position: Jade Z-up metres", "objects": objs},
                      open(os.path.join(out, f"{base}.json"), "w"), indent=1)
    json.dump(index, open(os.path.join(out, "_sounds.json"), "w"), indent=1)
    kinds = collections.Counter(e["kind"] for e in index.values())
    print(f"worlds with sound objects {tot['worlds']}, objects {tot['objects']}, distinct sounds {len(index)} "
          f"({dict(kinds)}), with extracted WAV {sum(1 for e in index.values() if e['wav'])}")


if __name__ == "__main__":
    main()
