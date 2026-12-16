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

Usage: sound_tables.py   (reads extracted/sound/wav/_sounds.json)
"""
import json
import os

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
             "IndianMan_01": ["indian_1"], "IndianGuard_01": ["indian_1"]}


def creatures(sounds):
    out = {}
    for name, banks in CREATURES.items():
        mine = sorted((duration(s), "/Game/Pop/Sound/" + os.path.splitext(s["wav"])[0]) for s in sounds
                      if s["bank"].split("/")[-1] in banks and s.get("wav") and duration(s) < 4.0)
        k = max(len(mine) // 3, 1)
        out[name] = {"attack": [p for _, p in mine[:k]], "hurt": [p for _, p in mine[k:2 * k]] or [p for _, p in mine[:k]],
                     "death": [p for _, p in mine[2 * k:]] or [p for _, p in mine[-1:]]}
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
    cr = creatures(sounds)
    json.dump(cr, open(os.path.join(REPO, "unreal", "Config", "PopCreatureSounds.json"), "w"), indent=1)
    print("creatures:", ", ".join(f"{k} {len(v['attack'])}/{len(v['hurt'])}/{len(v['death'])}" for k, v in cr.items()))
    print("surfaces:", ", ".join(f"{v['name']} {len(v['steps'])}/{len(v['landings'])}" for v in out.values()))


if __name__ == "__main__":
    main()
