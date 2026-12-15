"""Enhanced Input assets for the player (runs inside the editor's Python): /Game/Pop/Input/IA_*, IMC_Gameplay.

Layout = docs/input-and-movement.md section 6 (PS5 DualSense default, same physical buttons on Xbox, keyboard/mouse).
Every mapping is player-mappable with its own name per device ("Jump_Pad", "Jump_KBM"), so the Controls menu
(UEnhancedInputUserSettings key profiles, enabled in DefaultInput.ini) can rebind gamepad and keyboard separately.
Dead zones and response curves for the sticks are applied in C++ (APopCharacter, user-adjustable), not here.

Usage (headless, via tools/ue_run.sh): ue_input.py      Summary in <repo>/scratch/ue/ue_input.out.
"""
import os

import unreal

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIR = "/Game/Pop/Input"
EAS = unreal.EditorAssetLibrary
VT = unreal.InputActionValueType

# action: (value type, display name, category, [(device, key, modifiers)])
# modifiers: "neg" (negate), "swz" (swizzle YXZ: a 1D key drives Y)
ACTIONS = {
    "Move": (VT.AXIS2D, "Move", "Movement", [
        ("Pad", "Gamepad_Left2D", []),
        ("KBM_Up", "W", ["swz"]), ("KBM_Down", "S", ["swz", "neg"]),
        ("KBM_Left", "A", ["neg"]), ("KBM_Right", "D", [])]),
    "LookMouse": (VT.AXIS2D, "Camera (mouse)", "Camera", [("KBM", "Mouse2D", [])]),
    "LookStick": (VT.AXIS2D, "Camera (stick)", "Camera", [("Pad", "Gamepad_Right2D", [])]),
    "Walk": (VT.BOOLEAN, "Walk (hold)", "Movement", [("KBM", "LeftControl", [])]),
    "Jump": (VT.BOOLEAN, "Jump / wall run", "Movement", [("Pad", "Gamepad_FaceButton_Bottom", []), ("KBM", "SpaceBar", [])]),
    "Attack": (VT.BOOLEAN, "Attack", "Combat", [("Pad", "Gamepad_FaceButton_Left", []), ("KBM", "LeftMouseButton", [])]),
    "Roll": (VT.BOOLEAN, "Roll / dodge", "Movement", [("Pad", "Gamepad_FaceButton_Right", []), ("KBM", "LeftShift", [])]),
    "Vault": (VT.BOOLEAN, "Vault / dagger power", "Combat", [("Pad", "Gamepad_FaceButton_Top", []), ("KBM", "E", [])]),
    "Rewind": (VT.BOOLEAN, "Rewind (Sands of Time)", "Dagger", [("Pad", "Gamepad_RightTrigger", []), ("KBM", "RightMouseButton", [])]),
    "Block": (VT.BOOLEAN, "Block", "Combat", [("Pad", "Gamepad_LeftTrigger", []), ("KBM", "Q", [])]),
    "SlowMotion": (VT.BOOLEAN, "Slow motion / special", "Dagger", [("Pad", "Gamepad_RightShoulder", []), ("KBM", "F", [])]),
    "CenterCamera": (VT.BOOLEAN, "Center camera / lock on", "Camera", [("Pad", "Gamepad_LeftShoulder", []), ("KBM", "Tab", [])]),
    "FirstPerson": (VT.BOOLEAN, "First-person look", "Camera", [("Pad", "Gamepad_RightThumbstick", []), ("KBM", "MiddleMouseButton", [])]),
    "Map": (VT.BOOLEAN, "Map / objectives", "Menu", [("Pad", "Gamepad_Special_Left", []), ("KBM", "M", [])]),
    "Pause": (VT.BOOLEAN, "Pause / menu", "Menu", [("Pad", "Gamepad_Special_Right", []), ("KBM", "Escape", [])]),
}


def log(msg):
    unreal.log_warning("[ue_input] " + msg)
    os.makedirs(os.path.join(REPO, "scratch", "ue"), exist_ok=True)
    with open(os.path.join(REPO, "scratch", "ue", "ue_input.out"), "a") as f:
        f.write(msg + "\n")


def asset(name, cls, factory):
    path = f"{DIR}/{name}"
    if EAS.does_asset_exist(path):
        return unreal.load_asset(path)
    return unreal.AssetToolsHelpers.get_asset_tools().create_asset(name, DIR, cls, factory)


def key(name):
    k = unreal.Key()
    k.import_text(name)
    return k


def main():
    imc = asset("IMC_Gameplay", unreal.InputMappingContext, unreal.InputMappingContext_Factory())
    imc.unmap_all()
    n = 0
    for act, (vt, display, cat, maps) in ACTIONS.items():
        ia = asset("IA_" + act, unreal.InputAction, unreal.InputAction_Factory())
        ia.set_editor_property("value_type", vt)
        EAS.save_loaded_asset(ia)
        for dev, kname, mods in maps:
            imc.map_key(ia, key(kname))
            n += 1
        # map_key returns a copy: edit the stored mappings in place afterwards
    mappings = imc.get_editor_property("default_key_mappings").get_editor_property("mappings") \
        if hasattr(imc, "default_key_mappings") or True else None
    by_action = {}
    for i, m in enumerate(mappings):
        by_action.setdefault(m.action.get_name()[3:], []).append(i)
    for act, (vt, display, cat, maps) in ACTIONS.items():
        for idx, (dev, kname, mods) in zip(by_action.get(act, []), maps):
            m = mappings[idx]
            ml = []
            for mod in mods:
                if mod == "neg":
                    ml.append(unreal.new_object(unreal.InputModifierNegate, outer=imc))
                elif mod == "swz":
                    s = unreal.new_object(unreal.InputModifierSwizzleAxis, outer=imc)
                    s.set_editor_property("order", unreal.InputAxisSwizzle.YXZ)
                    ml.append(s)
            m.set_editor_property("modifiers", ml)
            pk = unreal.new_object(unreal.PlayerMappableKeySettings, outer=imc)
            pk.set_editor_property("name", f"{act}_{dev}")
            pk.set_editor_property("display_name", f"{display}" + (" (gamepad)" if dev == "Pad" else ""))
            pk.set_editor_property("display_category", cat)
            m.set_editor_property("setting_behavior", unreal.PlayerMappableKeySettingBehaviors.OVERRIDE_SETTINGS)
            m.set_editor_property("player_mappable_key_settings", pk)
            mappings[idx] = m
    dkm = imc.get_editor_property("default_key_mappings")
    dkm.set_editor_property("mappings", mappings)
    imc.set_editor_property("default_key_mappings", dkm)
    EAS.save_loaded_asset(imc)
    log(f"{len(ACTIONS)} actions, {n} mappings in IMC_Gameplay ({len(mappings)} stored)")


main()
