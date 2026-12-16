#!/usr/bin/env python3
"""Resolve the sounds referenced by objects (tools/sound_map.py) to playable WAVs: bank events and non-audio resources.

Bank layout (.sb0, PoP SoT PC; see sound.py / sound_events.py): section1 = events (0x64 bytes: +0 id, +4 type,
+8 index of a section2 resource), section2 = resources (0x80 bytes: +0 id, +4 type), then sectionX (tables).
  event types 1, 2, 5, 8, 10 point at a resource; type 4 (control) and type 11 (reference into another bank by name,
  +0x2c) do not.
  resource 1 = audio (sound.py WAV), 5/11/12 = sequence (sound_events.py: assembled WAV, or its single member),
  6/13 = layer (assembled WAV), 10 = random: +0x0c sectionX offset of the table, +0x18 count, entries 0x0c bytes
  (u32 section2 index, u32 weight 0x5555 ~ 1/3, u32 0) -> one of the members plays.
Updates OUT/_sounds.json in place: "wav" = first playable variant (path under /Game/Pop/Sound, as ue_audio.py
imports it: <bank>/<id>.wav or Events/<bank>/<file>.wav), "variants" = all variants (random groups), "via" = how it
was resolved. Re-runnable.

Usage: sound_resolve.py [BANK_DIR] [WAV_DIR] [EVENTS_DIR] [MAP_DIR]
       (defaults extracted/sound/{banks,wav,events,map})
"""
import collections
import json
import os
import struct
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEQ, LAYER, RANDOM, SILENCE = (5, 11, 12), (6, 13), (10,), (8, 15)


def parse_bank(d):
    ver, n1, n2 = struct.unpack_from("<3I", d, 0)
    if ver not in (0xA0002, 0xA0004):
        return None
    s2 = 0x1c + n1 * 0x64
    sx = s2 + n2 * 0x80
    res = [struct.unpack_from("<II", d, s2 + i * 0x80) for i in range(n2)]
    events = {}
    for i in range(n1):
        eid, typ, ix = struct.unpack_from("<III", d, 0x1c + i * 0x64)
        # type 11 refers to another bank by name (+0x2c, e.g. a voice bank chosen per level) and type 4 is a control
        # event: neither points at a resource of this bank
        events[eid] = res[ix][0] if ix < n2 and typ not in (4, 11) else None
    rand = {}
    for i, (rid, t) in enumerate(res):
        if t in RANDOM:
            e = s2 + i * 0x80
            off, cnt = struct.unpack_from("<I", d, e + 0x0c)[0], struct.unpack_from("<I", d, e + 0x18)[0]
            mem = []
            for c in range(min(cnt, 64)):
                j = struct.unpack_from("<I", d, sx + off + 0x0c * c)[0] & 0x3FFFFFFF
                if j < n2:
                    mem.append(res[j][0])
            rand[rid] = mem
    return {"events": events, "types": dict(res), "random": rand}


def main(argv):
    snd = os.path.join(REPO, "extracted", "sound")
    bank_dir, wav_dir, ev_dir, map_dir = (argv + [None] * 4)[:4]
    bank_dir = bank_dir or os.path.join(snd, "banks")
    wav_dir = wav_dir or os.path.join(snd, "wav")
    ev_dir = ev_dir or os.path.join(snd, "events")
    map_dir = map_dir or os.path.join(snd, "map")
    banks = {}
    for root, _, files in os.walk(bank_dir):
        for fn in files:
            if fn.endswith(".sb0"):
                b = parse_bank(open(os.path.join(root, fn), "rb").read())
                if b:
                    banks.setdefault(fn[:-4], b)
    # localised banks live in english/ (bank names in the WAV index carry that prefix)
    wav_of = {(s["bank"].split("/")[-1], s["id"]): s["wav"] for s in json.load(open(os.path.join(wav_dir, "_sounds.json"))) if s.get("wav")}
    seqs = {(e["bank"].split("/")[-1], e["id"]): e for e in json.load(open(os.path.join(ev_dir, "_events.json")))}

    def resolve(bank, rid, depth=0):
        """List of playable WAV paths (under /Game/Pop/Sound) for a resource."""
        if depth > 4 or bank not in banks:
            return []
        t = banks[bank]["types"].get(rid)
        if t == 1:
            w = wav_of.get((bank, rid))
            return [w] if w else []
        if t in SEQ or t in LAYER:
            e = seqs.get((bank, rid), {})
            if e.get("wav"):
                return ["Events/" + e["wav"]]
            if t in SEQ and e.get("members"):
                return resolve(bank, e["members"][0], depth + 1)
            return []
        if t in RANDOM:
            return [w for m in banks[bank]["random"].get(rid, []) for w in resolve(bank, m, depth + 1)[:1]]
        return []

    path = os.path.join(map_dir, "_sounds.json")
    index = json.load(open(path))
    st = collections.Counter()
    for sid, e in index.items():
        b, n = banks.get(e["bank"]), int(sid, 16)
        if e["kind"] == "event":
            rid = b["events"].get(n) if b else None
            if rid is None:
                st["event without resource"] += 1
                continue
            via = f"event -> {rid:08x}"
        else:
            rid, via = n, "resource"
        t = b["types"].get(rid) if b else None
        variants = resolve(e["bank"], rid)
        if variants:
            e["wav"], e["variants"], e["via"] = variants[0], variants, via + ("" if t == 1 else f" (type {t})")
            st[f"{e['kind']} resolved"] += 1
        else:
            st[f"{e['kind']} no wav (type {t})"] += 1
    json.dump(index, open(path, "w"), indent=1)
    print("sounds:", len(index), dict(sorted(st.items())), "with wav:", sum(1 for e in index.values() if e.get("wav")))


if __name__ == "__main__":
    main(sys.argv[1:])
