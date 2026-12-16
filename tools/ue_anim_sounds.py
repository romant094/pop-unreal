"""Animation sound events into Unreal (runs inside the editor's Python): extracted/characters/_anim_sounds.json
(tools/anim_sounds.py) -> AnimNotify_PlaySound on the clips (notify track "PopSound", replaced on every run), so the
sounds play whenever a clip plays (sword swings, grunts, landings ...). Surface banks (sw*) are skipped: footsteps
come from the surface under the feet (APopCharacter::FootstepTick). Random groups: UPopSoundNotify with all variants (plays one at random).

Usage (headless, via tools/ue_run.sh): ue_anim_sounds.py   Summary in <repo>/scratch/ue/ue_anim_sounds.out.
"""
import json
import os

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EAS = unreal.EditorAssetLibrary
AL = unreal.AnimationLibrary
TRACK = "PopSound"


def log(msg):
    unreal.log_warning("[ue_anim_sounds] " + msg)
    with open(os.path.join(REPO, "scratch", "ue", "ue_anim_sounds.out"), "a") as f:
        f.write(msg + "\n")


def main():
    data = json.load(open(os.path.join(REPO, "extracted", "characters", "_anim_sounds.json")))
    for char, clips in data.items():
        n = clips_done = 0
        for clip, events in clips.items():
            path = f"/Game/Pop/Characters/{char}/SkeletalMeshes/{char}{clip}"
            seq = unreal.load_asset(path) if EAS.does_asset_exist(path) else None
            if not seq:
                continue
            if TRACK in [str(t) for t in AL.get_animation_notify_track_names(seq)]:
                AL.remove_animation_notify_track(seq, TRACK)
            evs = [(t, ws) for t, ws in events if "/Sound/sw" not in ws[0]]
            if not evs:
                EAS.save_loaded_asset(seq)
                continue
            AL.add_animation_notify_track(seq, TRACK)
            length = seq.get_play_length()
            for t, ws in evs:
                snds = [s for s in (unreal.load_asset(w) for w in ws) if s]
                if not snds:
                    continue
                notify = AL.add_animation_notify_event(seq, TRACK, min(t, max(length - 0.01, 0.0)), unreal.PopSoundNotify)
                if notify:
                    notify.set_editor_property("sounds", snds)
                    n += 1
            EAS.save_loaded_asset(seq)
            clips_done += 1
        log(f"{char}: {n} sound notifies on {clips_done} clips")


main()
