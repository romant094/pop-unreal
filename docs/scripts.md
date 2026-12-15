# Scripts / AI in PoP: The Sands of Time (PC) — findings and recommendation

Research only (task 1.14). Numbers come from scripts in `tools/research/` (`ai_stats.py`, `ai_functions.py`,
`anim_sound.py`, `sound_refs.py`) run over all 77 360 unpacked records. Layouts follow Ray1Map's Jade serializers
(github.com/BinarySerializer/Ray1Map, `Serializable/AI`).

## What the data is

| Piece | Record layout | Count |
|---|---|---|
| AI instance | 8 bytes: u32 model key, u32 vars key. A `.gao` points to it (e.g. Prince.gao → `cc000427`) | 6116 |
| AI model | list of (u32 key, 4-char tag): `.ofc` functions, `.ova` variables, `.ttt`, `.gri`, `.wow`, `.txg` | 149 models, 2205 entries |
| AI function `.ofc` | i32 local stack size, u32 node bytes, nodes × 8 bytes (i32 parameter, u16 node type, u8 flags, u8 category), u32 string bytes, strings | 1516 functions, 311 376 nodes (median 46, max 14 330), 2.6 MB |
| `.ttt` | per-model tables (probably trigger / text tables, `AI_TT` in Ray1Map), not decoded | 472, 2.6 MB |
| AI variables `.ova` | initial values of model variables (names not stored in the binary data) | 127 |
| Animation events | AI-function events inside animation track lists (`anims.py` keeps their nodes) | 2185 track lists with ~60 000 nodes |

The header layout matches all 1516 functions exactly, so the bytecode is complete in the data: the PC build
interprets node trees (it does not rely on functions compiled into the exe). 268 functions keep a string buffer
with debug text (comments, local variable names, a few function names such as `fn_SaveGameProcess`,
`fn_ProcessMeeleeWeaponHits`, `fn_SetNbBhv_OrientToObjectTransitions`); most functions carry no names.

Script-related level objects (by `.gao` name): 3133 camera objects, 1837 waypoint / network nodes
(`*_NET_WaypointA_00`), 410 doors / levers, 46 explicit triggers; detection zones are COL instances
(ZDM/ZDE) attached to objects (not exported yet). Sound playback is started from AI code: bank event ids do not
appear as plain constants in the data (numpy scan: only coincidental matches), so "which sound plays where"
(task 1.12) also depends on the AI.

## What decoding would take

1. A node interpreter / pretty printer: node type → keyword, operator, engine function, variable or constant.
   The node type numbering is game specific. Ray1Map has a table only for a **PoP SoT PS2 prototype**
   (`AI_Links_PoP_SoT_PS2_Proto.cs`); the PC final build will be close but must be verified per node type.
2. Variable names: not in the binary data; only types/initial values. Readable output will use generated names.
3. Engine function semantics (hundreds of native functions: `OBJ_*`, `ACT_*`, `SND_*`, `COL_*` …) have to be
   re-implemented in Unreal anyway.

Effort estimate: a pretty printer for the pilot level and the Prince model is days; a faithful interpreter of
all 311k nodes on top of Unreal is months and still needs every native function rewritten.

## Recommendation

Rewrite gameplay in Unreal (Blueprints/C++), and decode AI **selectively** as a reference:

- Write a node-tree dumper (`tools/ai_dump.py`) using the PS2-prototype link table as a starting point, run it on
  the Prince model and on the scripts of `0101_Entree` (doors, cameras, tutorial triggers), and read the logic
  to reproduce it.
- Extract data that is easy to trust: constants (timings, distances, sound event ids via the dumper),
  waypoint networks and detection zones (geometry), camera objects (positions, targets).
- Do not port the AI system itself; Prince movement/parkour/combat (Phase 3) will be built with modern UE systems
  (Motion Matching / Mover, Gameplay Ability System), using the decoded scripts and the exported animations as
  the specification.

**Decision (owner, 2026-12-15):** gameplay is written anew in Unreal; the AI dumper is built now as reference.

## Dumper (done)

`tools/ai_links.py extracted/ai/links.json` (downloads Ray1Map link tables), then
`tools/ai_dump.py extracted/prince/ROOT extracted/ai/links.json extracted/ai/dump` → one pseudo-code file per
function, grouped by model, with the objects that use it. Example (`activator_door_ad_init`):

```
    TIMEWait(0.1)
    local_0 = AIMainActorGet(0)
    if !(var_96 && local_0.COLBVObjectObject(var_96)) goto L17
    GRPInvisibleSet(0)
    goto L35
```

Decoding rules: postfix stack machine; jumps are relative (target = node index + parameter); JumpFalse into a
JumpFalseSP node is the left side of `&&` (JumpTrue/JumpTrueSP: `||`); `Ultra` pops an object and the next call
runs on it; engine-function arity is inferred from stack balance over all calls (1024 of ~25k calls unknown).
Gaps: user procedure calls (`proc_t<n>`) and their parameter passing; global variable names (printed `var_<offset>`).
Sounds: AI instance vars hold sound keys `0xF0000000 | Dare id` → `tools/sound_map.py` (task 1.12).
