# Input and movement — requirements and best practices (Phase 3)

Owner requirements (2026-12-15):
- Gamepad is mandatory. All controls (gamepad and keyboard/mouse) can be remapped in the game's settings menu.
- Movement like modern games: stick deflection sets the speed (slow walk → run), not a binary walk/run switch.

## 1. Input architecture (UE 5.9)

- **Enhanced Input only.** Input Actions (IA_Move, IA_Look, IA_Jump, IA_Action, IA_Rewind, IA_Block, IA_Roll,
  IA_Camera, IA_Pause …) and Input Mapping Contexts per mode: `IMC_Gameplay`, `IMC_Combat` (added on top),
  `IMC_Rewind`, `IMC_UI`. Modes switch by adding/removing contexts with priorities, not by branching in code.
- **Remapping:** Project Settings → Enhanced Input → enable *User Settings*; give every remappable mapping
  *Player Mappable Key Settings* (unique name, display name, category). Rebinding goes through
  `UEnhancedInputUserSettings` (key profiles, `MapPlayerKey` / `UnMapPlayerKey`), saved per user, with
  "reset to defaults". Separate slots for gamepad and keyboard/mouse; detect conflicts and offer swap.
  Reference implementation: Epic's **Lyra** sample (settings screens, key profiles, gamepad sensitivity).
- **UI fully usable with the gamepad:** CommonUI (input routing, focus, back button), button glyphs that switch
  to the last used device (Xbox / PlayStation / keyboard), no mouse-only screens.
- **Device switching at any time** (keyboard ↔ gamepad) without a restart; glyphs follow.

## 2. Sticks: dead zones and response curves

- **Radial dead zone, scaled** (not per-axis): use the length of the stick vector; below the inner dead zone
  the output is 0, then rescale `(len - inner) / (outer - inner)` so movement starts smoothly from 0; clamp at
  the outer dead zone (~0.95) so the full speed is reachable on worn sticks. Per-axis dead zones snap the
  direction to cardinals. In Enhanced Input: Dead Zone modifier, type *Radial*, Lower/Upper thresholds.
- **Defaults to tune:** left stick inner 0.15–0.20 (movement tolerates a larger dead zone), right stick
  0.10–0.15; outer 0.95. Expose both in settings (range 0–0.4).
- **Response curve** is separate from the dead zone: an exponent (1.0 linear … 2.0 smooth) on the magnitude,
  exposed in settings; right stick camera usually needs a non-linear curve plus optional acceleration.
- **Camera (right stick):** separate X/Y sensitivity (range at least ±50% of default), invert X / invert Y,
  optional acceleration, auto-centering toggle.

## 3. Analog movement (speed from stick deflection)

- **Never normalize the move vector.** Direction = camera-relative stick direction; magnitude = processed
  stick length (after the radial dead zone and curve), capped at 1.0.
- **Speed = f(magnitude)**, continuous: e.g. `speed = lerp(MinWalkSpeed, RunSpeed, curve(magnitude))`, with
  a short plateau near full deflection so running is easy to hold. The original Prince clips give the
  reference speeds: walk `act_003` 0.77 m/s, jog `act_006` 3.3 m/s, run `act_004` 5.2 m/s.
- **Character Movement / Mover:** feed the analog vector to `AddMovementInput` (scale = magnitude) or Mover's
  input; set `MinAnalogWalkSpeed` low (the Third Person template default is often too high, making the walk
  range hard to hit); acceleration/braking and rotation rate tuned so small deflections give slow, precise
  steps on ledges and beams.
- **Animation:** Motion Matching (Pose Search, see Epic's *Game Animation Sample*) or a speed-driven blend
  space; the animation follows the actual velocity, so every speed between walk and run looks right.
  Keyboard: WASD = full speed, a walk modifier key (hold/toggle) gives the slow speed.
- **Precision zones:** on beams, ledges and walls the parkour system can clamp speed or snap to the path;
  stick magnitude still controls the pace.

## 4. Settings menu (Controls)

Remap all actions (gamepad + keyboard/mouse, per device) · reset to defaults · left/right stick dead zones ·
response curves · camera sensitivity X/Y · invert X/Y · camera acceleration · vibration on/off and strength ·
hold/toggle for sprint-like and long-hold actions (rewind, block, wall-run if held) · swap sticks (left-handed) ·
button glyph style (auto / Xbox / PlayStation).

## 5. Accessibility (Xbox Accessibility Guideline 107, Game Accessibility Guidelines)

- Remap whole actions, including stick clicks and D-pad; in-game remapping even though the platform has one.
- Sensitivity adjustment for each analog input, at least ±50% of the default.
- Avoid long holds and rapid mashing; offer toggles / auto-hold (e.g. rewind, block).
- All menus work with the same device as gameplay.

## 6. Gamepad layout (default: PlayStation 5 DualSense; Xbox supported equally)

Glyphs follow the connected/last used device (PlayStation, Xbox or keyboard); a setting can force a glyph style.

| Action | PS5 DualSense | Xbox | Keyboard / mouse |
|---|---|---|---|
| Move (analog speed) | Left stick | Left stick | WASD (+ walk modifier) |
| Camera | Right stick | Right stick | Mouse |
| Jump / wall-run | ✕ Cross | A | Space |
| Attack | □ Square | X | LMB |
| Roll / dodge | ○ Circle | B | Shift |
| Vault / dagger power | △ Triangle | Y | E |
| Rewind (Sands of Time) | R2 (hold or toggle) | RT | RMB |
| Block | L2 | LT | Q |
| Slow-motion / special dagger | R1 | RB | F |
| Center camera / lock-on | L1 | LB | Tab |
| First-person look | R3 | RS click | MMB |
| Map / objectives | Touchpad press | View | M |
| Pause / menu | Options | Menu | Esc |
| Quick menu | Create | Share | F12 |

**Layout presets in settings:** "Default" (table above), "Classic PoP" (close to the original 2003 console
layout), "Left-handed" (sticks swapped), plus "Custom": any action can be rebound per device; presets are a
starting point and custom changes are saved per user (Enhanced Input key profiles).

DualSense on PC: buttons, sticks and triggers via Unreal's standard gamepad input (SDL/Steam Input or the
platform driver); light bar, haptics and adaptive triggers need a DualSense plugin — optional, the game must
work fully without them. Vibration and trigger effects get on/off + strength in settings.

## Sources

- Epic: Enhanced Input (incl. player-mappable keys, User Settings) — dev.epicgames.com/documentation/unreal-engine/enhanced-input-in-unreal-engine
- Epic forums: Player Mappable Keys tutorial; Lyra `LyraSettingsLocal` as reference implementation
- Game Developer: "Doing thumbstick dead zones right" (radial scaled dead zone)
- Epic: Motion Matching; Game Animation Sample Project
- Xbox Accessibility Guideline 107 (Input) — learn.microsoft.com/gaming/accessibility/xbox-accessibility-guidelines/107
- Game Accessibility Guidelines — gameaccessibilityguidelines.com
- Epic forums: analog walk/run from stick magnitude (do not normalize; MinAnalogWalkSpeed)

## Implementation (Phase 3.1)

- `unreal/Source/PopUnreal/PopCharacter.*`: movement and camera; `PopMoveMath.h`: radial dead zone, speed curve.
- `PopControlSettings.*`: per-user settings (GameUserSettings.ini) and key rebinding through
  `UEnhancedInputUserSettings` (mapping names `<Action>_Pad`, `<Action>_KBM`, `Move_KBM_Up/Down/Left/Right`); layout
  presets; PS5 / Xbox button labels.
- `PopControlsMenu.*`: pause menu (Options / Esc), the Controls screen built in C++ (UMG, gamepad navigation).
- Classic PoP preset: Rewind L1, Roll / wall run R1, Block R2, Center camera L2, Slow motion Circle (the rest as
  Default). Left-handed: sticks swapped.
