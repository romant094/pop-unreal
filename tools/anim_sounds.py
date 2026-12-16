#!/usr/bin/env python3
"""Sounds fired by animation events (footsteps, sword swings, grunts) -> extracted/characters/_anim_sounds.json.

Animation track lists carry events (tools/anims.py); an event with an AI call holds its arguments as AI nodes, and a
node of type 47 with a value 0xF0xxxxxx is a sound key (low 24 bits = bank event / resource id, the same keys the AI
code uses: "sound:f0..."). The event's time is the sum of the frame counts of the events before it / the action
item's frame rate. Sound ids are resolved to WAVs through the banks like tools/sound_resolve.py.
Characters: owner gao -> action kit (Prince with his context kits, as tools/characters.py names the clips act_NNN[_i]).
Output: {character: {clip: [[time_s, [sound asset paths]], ...]}}.

Usage: anim_sounds.py [UNPACKED_ROOT]
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import anims  # noqa: E402
import sound_resolve as sr  # noqa: E402
from characters import gao_name  # noqa: E402
from jade import Index  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# character (Unreal asset folder) -> owner gao names of its action kit (first found wins) + context kit owner prefix
OWNERS = {"Prince": ["Prince"], "SandMan_01": ["ACT_SandMan_01"], "SandMan_02": ["ACT_SandMan_02"],
          "SandMan_03": ["ACT_SandMan_03"], "SandGuard_02": ["ACT_SandGuard_02"], "SandWarrior_01": ["ACT_SandWarrior_01"],
          "SandForgeron_01": ["ACT_SandForgeron_01"], "SandCourtesan_01": ["ACT_SandCourtesan_01"],
          "SandEunuch_01": ["ACT_SandEunuch_01"], "SandHero_01": ["ACT_SandHero_01"], "SandKing": ["ACT_SandKing"],
          "IndianMan_01": ["ACT_IndianMan_01"], "IndianGuard_01": ["ACT_IndianGuard_01"], "SandScarabe": ["ACT_SandScarabe"],
          "SandBird_01": ["ACT_SandBird_01"], "Vizier": ["ACT_Vizier_Fight", "ACT_Vizier"]}


def main(argv):
    ix = Index(argv[0] if argv else os.path.join(REPO, "extracted", "prince"))
    gao = {}
    for k in ix.loc:
        d = ix.get(k)
        if d is not None and d[:4] == b".gao":
            gao.setdefault(gao_name(d)[0].rsplit(".gao", 1)[0], d)
    banks = {}
    for root, _, files in os.walk(os.path.join(REPO, "extracted", "sound", "banks")):
        for fn in files:
            if fn.endswith(".sb0"):
                b = sr.parse_bank(open(os.path.join(root, fn), "rb").read())
                if b:
                    banks.setdefault(fn[:-4], b)
    sounds = json.load(open(os.path.join(REPO, "extracted", "sound", "wav", "_sounds.json")))
    wav_of = {(s["bank"].split("/")[-1], s["id"]): "/Game/Pop/Sound/" + os.path.splitext(s["wav"])[0] for s in sounds if s.get("wav")}

    def resolve(n):
        for bank, b in sorted(banks.items()):
            rid = b["events"].get(n) if n in b["events"] else (n if n in b["types"] else None)
            if rid is None:
                continue
            mem = b["random"].get(rid, [rid])
            out = [wav_of[(bank, m)] for m in mem if (bank, m) in wav_of]
            if out:
                return out
        return []

    context = [(n.split("_ActKit")[0], d) for n, d in gao.items() if "_ActKit" in n]
    result, total = {}, 0
    for char, owners in OWNERS.items():
        d = next((gao[o] for o in owners if o in gao), None)
        kit = anims.find_kit(ix, [d]) if d else None
        if not kit:
            continue
        keys = list(struct.unpack_from(f"<{len(ix.get(kit)) // 4}I", ix.get(kit)))
        for owner, cd in context:  # the Prince's context kits fill the empty slots (characters.py)
            if owner == char:
                ck = anims.find_kit(ix, [cd])
                if ck:
                    ek = struct.unpack_from(f"<{len(ix.get(ck)) // 4}I", ix.get(ck))
                    if len(ek) == len(keys):
                        keys = [b or e for b, e in zip(keys, ek)]
        clips = {}
        for ai, ak in enumerate(keys):
            if not ak or ak not in ix.loc:
                continue
            try:
                act = anims.parse_action(ix.get(ak))
            except (anims.AnimError, struct.error):
                continue
            for ii, it in enumerate(act["items"]):
                if it["tracklists"][0] not in ix.loc:
                    continue
                try:
                    trs = anims.parse_tracklist(ix.get(it["tracklists"][0]))
                except (anims.AnimError, struct.error):
                    continue
                nm = f"act_{ai:03d}" + (f"_{ii}" if len(act["items"]) > 1 else "")
                ev = []
                for t in trs:
                    frame = 0
                    for e in t["events"]:
                        for par, ntype, _, _ in e.get("ai") or []:
                            u = par & 0xFFFFFFFF
                            if ntype == 47 and u >> 24 == 0xF0:
                                w = resolve(u & 0xFFFFFF)
                                if w:
                                    ev.append([round(frame / max(it["freq"], 1), 3), w])
                        frame += e["frames"]
                if ev:
                    clips[nm] = sorted(ev)
                    total += len(ev)
        if clips:
            result[char] = clips
    json.dump(result, open(os.path.join(REPO, "extracted", "characters", "_anim_sounds.json"), "w"), indent=1)
    print(f"animation sound events {total} in " + ", ".join(f"{c} {len(v)} clips" for c, v in result.items()))


if __name__ == "__main__":
    main(sys.argv[1:])
