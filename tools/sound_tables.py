#!/usr/bin/env python3
"""Sound tables for gameplay code: footsteps per walking surface -> unreal/Config/PopSurfaces.json, enemy voices
per enemy type -> unreal/Config/PopCreatureSounds.json.

The collision game materials carry a surface sound id (extracted/collision/*.gltf, primitive extras
game_material.sound); the surface banks sw*.sb0 hold the Prince's sounds per surface (steps, landings, slides).
Surface ids were matched to banks by where they occur (bridges -> wood, cages / prison -> metal, halls -> marble,
grottos / basins -> water puddles, harem / Farah's room -> drapes, aviary -> grass, the rest stone). Steps are the
short sounds of a bank (0.12-0.45 s), landings the longer ones (0.45-1.3 s).
ue_collision.py gives every collision section the physical material of its surface (SurfaceType<id+1>), and
APopCharacter plays a random step of the surface under the feet.

Enemy banks (sman*, sguard*, swar_01, shero_*, sking_*, senuch*, sblcksm*, swoman1, scarab*, sbird_*, indian_1) hold
4-8 voice sounds per creature; without names in the data they are split by length: the shortest third = attack
shouts, the middle = hurt, the longest = death.

Prince sounds -> unreal/Config/PopPrinceSounds.json: the sound ids his AI code plays (extracted/ai/dump/Prince_*:
"sound:f0XXXXXX" arguments), resolved through the banks like tools/sound_resolve.py: combat function 057ccb6e plays
f0030024 where a hit lands (hit FX at the target) and f0030040 (bank prblock) for a parried hit, f006007f when the
fight starts, f0030109 with the stance action 582 (voice), Bhv_Death f00f0043, Bhv_PushObject f00f0018.

Usage: sound_tables.py   (reads extracted/sound/wav/_sounds.json)
"""
import json
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# game material sound id -> (surface name, bank)
SURFACES = {0: ("Stone", "swstone1"), 2: ("Wood", "swwood1"), 3: ("Drape", "swdrape"), 5: ("Metal", "swmetal1"),
            7: ("Stone2", "swstone2"), 9: ("Water", "swwatpu1"), 10: ("Grass", "swgrass1"), 11: ("Stone3", "swstone1"),
            12: ("Marble", "swmrble1"), 13: ("Stone4", "swstone1")}


def duration(s):
    if s.get("samples"):
        return s["samples"] / s["rate"]
    per = 2 if s.get("codec") == "pcm" else 0.5  # bytes per sample per channel (16-bit PCM / 4-bit IMA)
    return s["size"] / (per * s["channels"] * s["rate"])


CREATURES = {"SandMan_01": ["sman1_1", "sman1_2"], "SandMan_02": ["sman2_1", "sman2_2"], "SandMan_03": ["sman2_3"],
             "SandGuard_02": ["sguard1", "sguard2"], "SandWarrior_01": ["swar_01"], "SandHero_01": ["shero_01", "shero_02", "shero_03"],
             "SandKing": ["sking_01", "sking_02", "sking_03"], "SandEunuch_01": ["senuch1", "senuch2", "senuch3", "senuch4"],
             "SandForgeron_01": ["sblcksm1", "sblcksm2"], "SandCourtesan_01": ["swoman1"],
             "SandScarabe": ["scarab01", "scarab02", "scarab03"], "SandBird_01": ["sbird_01", "sbird_03", "sbird_04"],
             "IndianMan_01": ["indian_1"], "IndianGuard_01": ["indian_1"],
             "Vizier": ["vizier_1", "vizier_2", "vizier_3", "vizier_4", "vizier_6", "vizier_7"]}


def creatures(sounds):
    out = {}
    for name, banks in CREATURES.items():
        mine = sorted((duration(s), "/Game/Pop/Sound/" + os.path.splitext(s["wav"])[0]) for s in sounds
                      if s["bank"].split("/")[-1] in banks and s.get("wav") and duration(s) < 4.0)
        k = max(len(mine) // 3, 1)
        out[name] = {"attack": [p for _, p in mine[:k]], "hurt": [p for _, p in mine[k:2 * k]] or [p for _, p in mine[:k]],
                     "death": [p for _, p in mine[2 * k:]] or [p for _, p in mine[-1:]]}
    return out


PRINCE = {"hit": [0x030024], "block": [0x030040], "fight": [0x06007F], "attack_voice": [0x030109],
          "death": [0x0F0043, 0x0F0011], "push": [0x0F0018],
          "slowmo": [0x0E0009]}  # Bhv_BeforeMainTrack / Bhv_FastForward: start / end of the slow-time power


def prince_sounds(sounds):
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import sound_resolve as sr
    banks = {}
    for root, _, files in os.walk(os.path.join(REPO, "extracted", "sound", "banks")):
        for fn in files:
            if fn.endswith(".sb0"):
                b = sr.parse_bank(open(os.path.join(root, fn), "rb").read())
                if b:
                    banks.setdefault(fn[:-4], b)
    wav_of = {(x["bank"].split("/")[-1], x["id"]): "/Game/Pop/Sound/" + os.path.splitext(x["wav"])[0] for x in sounds if x.get("wav")}
    out = {}
    for kind, ids in PRINCE.items():
        found = []
        for n in ids:
            for bank, b in sorted(banks.items()):
                rid = b["events"].get(n) if n in b["events"] else (n if n in b["types"] else None)
                if rid is None:
                    continue
                members = b["random"].get(rid, [rid])
                found += [wav_of[(bank, m)] for m in members if (bank, m) in wav_of]
                if found:
                    break
        out[kind] = found
    return out


def main():
    sounds = json.load(open(os.path.join(REPO, "extracted", "sound", "wav", "_sounds.json")))
    out = {}
    for sid, (name, bank) in SURFACES.items():
        mine = [s for s in sounds if s["bank"].split("/")[-1] == bank and s.get("wav")]
        asset = lambda s: "/Game/Pop/Sound/" + os.path.splitext(s["wav"])[0]  # noqa: E731
        steps = [asset(s) for s in mine if 0.12 <= duration(s) <= 0.45]
        lands = [asset(s) for s in mine if 0.45 < duration(s) <= 1.3]
        out[str(sid)] = {"name": name, "bank": bank, "surface_type": sid + 1, "steps": steps, "landings": lands}
    path = os.path.join(REPO, "unreal", "Config", "PopSurfaces.json")
    json.dump(out, open(path, "w"), indent=1)
    pr = prince_sounds(sounds)
    json.dump(pr, open(os.path.join(REPO, "unreal", "Config", "PopPrinceSounds.json"), "w"), indent=1)
    print("prince:", ", ".join(f"{k} {len(v)}" for k, v in pr.items()))
    cr = creatures(sounds)
    json.dump(cr, open(os.path.join(REPO, "unreal", "Config", "PopCreatureSounds.json"), "w"), indent=1)
    print("creatures:", ", ".join(f"{k} {len(v['attack'])}/{len(v['hurt'])}/{len(v['death'])}" for k, v in cr.items()))
    print("surfaces:", ", ".join(f"{v['name']} {len(v['steps'])}/{len(v['landings'])}" for v in out.values()))


if __name__ == "__main__":
    main()
