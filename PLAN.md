# PoP: The Sands of Time → Unreal Engine 5 — plan and progress

Personal, non-distributed port. Engine target: UE 5.9.
Machines: MacBook M5 Pro 48 GB (main, no installs; tools are stdlib Python 3.9);
`devmac` (SSH, M1 Pro 32 GB): UE 5.9, Xcode, Homebrew tools, copy in `~/Documents/projects/pop-unreal`. Details of formats: `README.md`.

Status: ✅ done · 🔶 partial · ⬜ not started

## Phase 1 — Data extraction (no installs) — ✅ closed 2026-12-15

| # | Task | Status | Result / notes |
|---|---|---|---|
| 1.1 | Game files from GOG-based repack, hash check | ✅ | `game/` (repack deleted, bonus in `bonus/`) |
| 1.2 | BIG archive + LZO unpacking | ✅ | `tools/bf.py`, `tools/lzo.py` → `extracted/prince/` |
| 1.3 | Textures (DXT1/5, BGRA, P8, P4, TGA, raw) | ✅ | 2379/2381 to PNG + 2 animated textures (frame lists in `_textures.json`). Format 11 = AlphaIntensity_4 (4 bpp, high nibble first, palette or intensity=alpha) — mostly shadow/lightmap-like atlases; odd records were TGA (1), raw 8 bpp (1), animated (2) |
| 1.4 | Static meshes (GEO), incl. skinned in bind pose | ✅ | `tools/geometry.py`: 7902/7902 GEO records parse (colour count at +0x14, has_normals after the skin block, per Ray1Map); +32 fixed incl. ropes, battering ram |
| 1.5 | Levels: objects, matrices, materials → OBJ + preview | ✅ | 337 worlds, `extracted/levels/`, `previews/` |
| 1.6 | Levels → glTF (nodes, instancing, alpha, vertex colours) | ✅ | `tools/gltf.py`, `extracted/gltf/` (+ shared `textures/`, 2058 PNG), Y-up baked into data (no root rotation), `_parked` dropped (`--keep-parked`); 337/337 pass `tools/gltf_check.py` |
| 1.7 | Sound banks → WAV | ✅ | `tools/sound.py`, 1783 files, 2.2 h; bit-exact vs vgmstream. Sequences (11 multi-part) and layered streams (5) assembled by `tools/sound_events.py` → `extracted/sound/events/`, identical to vgmstream; 133 random groups listed only (vgmstream has no PoP config for them) |
| 1.8 | Skeletons + skinning weights → glTF skin | ✅ | `tools/characters.py` → `extracted/characters/` (45 incl. ropes/chains; Prince, Farah, Vizier, 15 sand enemies, guards, faces…); Rest pose = bind pose from inverse bind matrices, feet at z = 0 (NightFarah's mesh is modelled lying, upright only in her animations); Blender check `tools/blender_check.py`: 31/31 import, 0 weightless verts, posed bone deforms mesh. 620 cloth/foliage meshes with skin but no palette stay static in levels |
| 1.9 | Animations (Prince, enemies, objects) | ✅ | `tools/anims.py` (action kit → action → track list → keys), exported by `characters.py` as glTF animations `act_NNN`: 1853 clips in 28 characters (Prince 653), 0 parse failures. Prince locomotion: act_003 walk 0.77 m/s, act_006 jog 3.3, act_004/005 run 5.2/4.7, act_199/200 side steps. Root motion on the character root node. Action names are not in the data (only kit indices) |
| 1.10 | Collision meshes | ✅ | `tools/collision.py` → `extracted/collision/<world>.gltf` (nodes `UCX_<object>`): 235/337 worlds (the rest are accessory/enemy sub-worlds or ≤5 objects), 2749 objects, 208k triangles; game material per primitive (surface sound id 0–12; slide/rebound unused = 0); detection zones (ZDM/ZDE): 1081 zones on 889 objects as `ZDX_*` nodes + `<world>_zones.json` |
| 1.11 | Lights, fog, sky parameters | ✅ | `tools/scene.py` → `extracted/scene/<world>.json`: 258/337 worlds, 4938 lights (4012 omni, 779 ambient, 116 spot, 31 direct), 434 fog volumes (colour, start, end); names agree with parsed types in 3103 of ~3300 hinted cases. Sky: only object names (88; sky domes are ordinary geometry in the level glTF); fog sub-volumes/links not parsed |
| 1.12 | Map sound events to objects (which sound plays where) | ✅ | `tools/sound_map.py` → `extracted/sound/map/<world>.json` + `_sounds.json`: sound keys = 0xF0000000 | Dare id in AI instance vars (per object) and AI functions (per model): 233 worlds, 2257 objects, 888 sounds (684 events, 204 resources, 197 with WAV). Events → resources (bank section1) not resolved |
| 1.13 | `POPData.BF` (menus, fonts), texture format 11 | ✅ | `tools/popdata.py` → `extracted/popdata/`: 80 files (63 DDS, `.mgm` menus = XML-like text, `.dat`); fonts: `tools/mft.py` → `fonts_decoded/` 12 × (512-wide alpha atlas + 224 glyphs, cp1251), UV match pixel sizes exactly, test string renders correctly |
| 1.14 | Scripts / AI / triggers (Jade AI) | ✅ | `docs/scripts.md`; dumper `tools/ai_dump.py` (+ `tools/ai_links.py` builds names from Ray1Map) → `extracted/ai/dump/<model>/<function>.txt`: 127 models, 1516 functions (781 named), 114k lines of pseudo-code; engine-call arity inferred (1024 of ~25k unknown); user procedures printed with pending args |
| 1.15 | Videos (Bink `.int`) | ✅ | `tools/videos.py` (ffmpeg, native Bink 1 decoder) → `extracted/video/`: 52/52 MP4 (H.264 CRF 18 + AAC, cinematics have 5 audio tracks: 0 ru, 1 fr, 2 es, 3 it, 4 de (whisper.cpp large-v3), tagged, Russian default), 21.5 min, durations match |

## Phase 2 — Unreal import (on devmac)

| # | Task | Status |
|---|---|---|
| 2.0 | devmac setup: git, git-lfs, Python 3.12, uv, ffmpeg, vgmstream, ImageMagick, Blender 5.3 | ✅ (git remote, cliclick, UE project `~/Documents/projects/PopUnreal`); fans: Macs Fan Control, CPU Core Average 50–80 °C, autostart |
| 2.1 | Import one level glTF, check scale, axes, materials | ✅ `tools/ue_import.py`: 0101_Entree → 209 meshes, 251 actors, 75 textures; ×100, Z-up OK |
| 2.2 | Master material: texture × vertex colour, alpha modes | ✅ `tools/ue_materials.py`: masters M_Pop_Opaque / Masked / Translucent / Additive / Subtract, MI per glTF material; vertex colours = per-object RLI (84% of primitives); blend / alpha test / threshold / full light from the Jade material layer; Nanite off on translucent meshes. 0101_Entree: 240 meshes, 497 slots → 79 instances, 0 unmatched |
| 2.3 | Batch import of all levels (Python in editor or Unreal MCP) | ✅ `tools/ue_batch.sh` / `ue_batch.py`: 337/337 levels, 12 014 static meshes, 0 failures, 0 unmatched material slots; textures shared in /Game/Pop/Textures; Content 1.7 GB |
| 2.4 | Lighting: Lumen + game fog/sky values | ✅ `tools/ue_lighting.py`: 337 maps; game lights → point/spot/directional (movable, no shadows), ambient → SkyLight, fog → ExponentialHeightFog, manual exposure PPV. Translucent/additive/subtract masters unlit, no specular |
| 2.5 | Audio: WAV → Sound Waves, ambient zones | ✅ (partial) `tools/ue_audio.py`: 1799 Sound Waves in /Game/Pop/Sound; 386 AmbientSound emitters at sound objects (loops auto-play, others wait for gameplay). Gap: 684 bank events → resource not resolved, so most object sounds are not placed |

## Phase 3 — Gameplay

| # | Task | Status |
|---|---|---|
| 3.1 | Prince character: skeletal mesh, animation set, movement | ✅ C++ module `unreal/Source/PopUnreal` (symlinked into the UE project): APopCharacter (analog speed from stick deflection, radial dead zones, response curves, stick camera rate), Enhanced Input assets (`tools/ue_input.py`), Controls menu (rebind per device, presets Default / Classic PoP / Left-handed, sliders, inversion, toggle holds, glyph style; saved per user), Prince skeletal mesh + locomotion blend space (`tools/ue_prince.py`), game collision (`tools/ue_collision.py`), PlayerStart (`tools/ue_pilot.py`). Tests: `tools/ue_playtest.sh` (-PopAutoTest: stick 0.3 → 52 cm/s, full → 520 cm/s, jump; -PopMenuTest: presets and rebinding) |
| 3.2 | Parkour: wall run, climb, ledges, poles (Motion Matching / Mover) | 🟡 `PopTraversal.*`: wall run up (→ ledge hang, or push off and fall), wall run along a wall (arc, jump off), ledge grab while falling, hang + shimmy, climb up, low ledge → climb straight up, drop; camera follows behind. Clips from the Prince AI behaviours (ACTActionSet N = act_N: Walling 77/78/83/93–96, LedgeHang 107/117/118). Test map /Game/Maps/Gym (`tools/ue_gym.py`) + `ue_playtest.sh /Game/Maps/Gym` with `-PopParkourTest=wallup|climb|side|hang`: all pass. Horizontal poles: grab while jumping/falling, hang + pendulum, turn with the stick, jump off (act_348, Prince_Bhv_SwingOnPole), axis from the pole object's visual bounds (`-PopParkourTest=pole` passes). Not yet: vertical poles, beams, ropes, ladders |
| 3.3 | Dagger of Time: rewind | ✅ `PopRewind.*`: UPopRewindComponent records transform / velocity / animation at 30 Hz (12 s ring buffer), UPopRewindSubsystem plays every history backwards while Rewind is held (or toggled), one sand tank per rewind (≤ 10 s; 2 tanks at start, max 4), sepia/desaturated post-process; test `-PopParkourTest=rewind`: 1.5 s rewind returns 1.5 s of running, no rewind without sand. Later: HUD sand tanks, slow motion, sand pickups, rewind on death |
| 3.4 | Combat and enemies | ✅ `PopEnemy.*` (sand creature SandMan_01: chase / attack / hurt / downed → gets up unless stabbed / absorbed), Prince combo 547→557→565, block (front only), Dagger finisher on Triangle (+1 sand tank), death → rewind undoes it or the level restarts, HUD (health, sand tanks). `tools/ue_characters.py` (was ue_prince.py) imports Prince + SandMan_01. Test `-PopParkourTest=combat`: block, 2 combos, absorb |
| 3.5 | Traps, levers, doors, triggers | ✅ `tools/gameplay_objects.py` → extracted/gameplay (6592 objects with AI in 281 worlds: model, transform, links from instance vars); `PopGameplayObject.*` (breakable, spikes, blade, saw, hurt/kill zone, door, plate, lever, portal → next map, checkpoint, pole marker) placed by `tools/ue_gameplay.py` in all maps: 264 breakables, 150 spikes, 55 blades, 18 saws, 35 hurt/kill zones, 111 doors, 82 plates, 12 levers, 98 portals, 127 checkpoints, 53 poles. Test `-PopParkourTest=objects` (Gym): crate breaks, plate opens the linked door. Trap timings approximate |
| 3.6 | Pilot: first level (0101_Entree) playable end to end | 🟡 playable: `tools/play.sh`. Game collision in all maps; portals carry the player seamlessly into the next map (shared world coordinates; return portal arms after leaving it); fall damage (> 8 m fatal, rewind undoes it). Smoke tests (`ue_playtest.sh`, `-PopTeleport=x,y,z,yaw`): start on the floor, tutorial wall run at TUT_VertWalling_1 → hang → climb to the upper level (15 m), portal → 0101_Porte, run on. Pending: a full manual playthrough (owner), tutorial prompts, scripted events (rampart break, arrows, cannonballs) |

## Phase 4 — Enhancement (needs installs)

| # | Task | Status |
|---|---|---|
| 4.1 | Audio: AI upsampling of 24 kHz sounds (AudioSR), denoise streams | 🟡 `tools/upsample_audio.py` (AudioSR basic, mps, venv scratch/venv/audiosr with pinned versions, padding to 5.12 s, one file at a time) → extracted/sound/wav_48k; running (~1485 files, ~6 h). Then re-import with ue_audio.py |
| 4.2 | Music from `bonus/pop_soundtrack/` instead of in-game streams | ✅ 36 tracks → extracted/music (ffmpeg WAV 44.1 kHz), `tools/ue_music.py`: /Game/Pop/Music, one looping non-spatial music actor per map (238 maps) by zone → track table `tools/music_map.json` (chosen from area and track titles) |
| 4.3 | Textures: AI upscale, PBR maps | ✅ upscale: `tools/upscale_textures.sh` (Real-ESRGAN x4plus ncnn-vulkan, GPU) → extracted/textures_x4 (2065 level + 37 character textures, 0 failures), `tools/ue_textures_x4.py` re-imports them in place (2069/2069). PBR maps deliberately skipped: the look is baked lighting (emissive), auto-generated normals from albedo add artefacts; revisit with the Lumen mode |

## Log

- 2026-12-14: extraction pipeline, textures, meshes, OBJ levels, previews, sound → WAV, glTF export of all levels.
- 2026-12-15: project copied to devmac; dev tools installed there; sound decoder verified bit-exact against vgmstream.
- 2026-12-15: devmac: origin remote, UE project PopUnreal, level 0101_Entree imported via Interchange (UE 5.9 blocks `../` image URIs, so the script stages glTF + textures in `scratch/ue_stage/`). Screenshot `scratch/ue_0101.png`.
- 2026-12-15: devmac fans: both on CPU Core Average 50→80 °C (was Airport Proximity), autostart on. Load test 10× `yes` 2 min: CPU 41→56 °C, fans 1507/1511 → 1724/1747 rpm, back to ~1490 after.
- 2026-12-15: glTF fixes: textures copied into `extracted/gltf/textures/` (UE 5.9 rejects `../`), Z-up→Y-up baked into vertices and node matrices (previews pixel-identical), parked objects dropped. UE re-import 0101_Entree: 207 meshes, 249 actors, 0 actors with −90° roll; `ue_import.py` no longer stages.
- 2026-12-15: skeletons/skins: skeleton = u32 list of bone .gao (parent = first bone key inside the bone record, local matrix as in any .gao); mesh .gao → GEO or LOD list (type 8) + palette (n × key, i); GEO skin matrices are inverse bind. Research scripts in `tools/research/`.
- 2026-12-15: animations: format from Ray1Map's Jade serializers (EVE track lists; PoP SoT: quaternion = 4×i16/32767, track gizmo = bone index, 0xFFFF = object root); track data length = in-memory size, events parsed sequentially. Blender renders of Prince run / Farah idle look right.
- 2026-12-15: collision: ColMap (u8 n + cob keys) → Cob (material, shape type, triangles/box/sphere/cylinder), layout from Ray1Map; 0101_Entree collision sits inside the visual bounds (playable area).
- 2026-12-15: lights: GRO type 2 record (version, 4-bit light type + flags, colour, near/far, spot angles, intensity), placed by the .gao that points to it; fog is light type 3 (near/far = start/end).
- 2026-12-15: sound: sequence/layer resources (section2 types 12/13) assembled like vgmstream ubi_sb.c (layer block version 4: header block + fixed blocks with per-layer sizes; the bank's +0x60 is not the stream size on PC). Sound→object mapping not possible without AI.
- 2026-12-15: textures: format codes from Ray1Map (TexFileType at +0x0A, JTX format at +0x28); format 11 = AlphaIntensity_4. POPData.BF: flat table (offset relative to table end, size, name).
- 2026-12-15: AI research: function record = stack size, node buffer (8-byte nodes), string buffer — matches all 1516 functions; recommendation in `docs/scripts.md`.
- 2026-12-15: videos: 52 Bink files converted with ffmpeg (no install needed beyond Homebrew ffmpeg).
- 2026-12-15: collision: game materials (u32 n, ids, 16-byte entries) and detection zones (COL_Instance → ColSet + specific ZDx) added; all ColMaps are referenced, worlds without collision checked.
- 2026-12-15: fonts .mft: 5248-byte header with a 23-byte glyph table (code, w, h, x, y above baseline, advance, UV) + 8-bit alpha atlas.
- 2026-12-15: GEO: colour count is the field at +0x14 and skinned GEO store i32 has_normals after the skin block → all GEO parse; levels/characters re-exported (0101: +5 objects).
- 2026-12-15: video audio languages detected with whisper.cpp large-v3, one track at a time: ru, fr, es, it, de (no English in the Russian build).
- 2026-12-15: AI dumper: postfix stack machine, relative jumps, && / || from JumpFalse→JumpFalseSP, Ultra = call on object, arity inferred from stack balance; sound keys 0xF0+Dare id found in AI vars → per-object sound map.
- 2026-12-15: owner: gameplay written anew in UE; gamepad mandatory with in-game remapping and analog speed — best practices in `docs/input-and-movement.md`.
- 2026-12-15: verification: `tools/verify.py` (all checks green, expected values in `tools/verify_expected.json`) and the review sheet `tools/visual_sheet.py` → `scratch/visual/index.html` (645 items, OK/problem marks, export notes) for the owner.
- 2026-12-15: characters: rest pose from inverse bind (was the stored skeleton pose); controls doc: PS5 + Xbox layouts, layout presets in settings.
- 2026-12-15: Phase 1 closed: all items done (1.1–1.15); self-review of the review sheet (levels, characters) passed; `tools/verify.py` green.
- 2026-12-16: 2.2: per-object vertex colours (RLI) found in the .gao visual (+18 after the GEO key: u32 n + colours; 0x80 = full bright), exported to COLOR_0 (27 267 of 32 443 primitives, was 25 of 487 in 0101_Entree). Material layer flags decoded (Ray1Map MAT_MTT: blend, alpha test + value, colour op) and used for glTF alpha modes instead of guessing from texture alpha (the guard was translucent). UE: masters + instances, `BakedLight` parameter (1 = original baked look, 0 = plain lit for Lumen). Editor scripts log to `scratch/ue/*.out` (Info logs are hidden in commandlets); `ue_import.py` deletes the old level folder first; `-AllowCommandletRendering` is needed to compile materials headless.
- 2026-12-16: 2.3–2.5: all 337 levels imported, lit and given sound emitters. Fog density constant tuned on screenshots (`FOG_K` = 3: density × span(m)); the bright quad in the 0101_Entree doorway is the game's stacked light-shaft mesh (solalhaburn). `ue_run.sh` force-kills the hung editor.
- 2026-12-16: 3.1: characters export one skin and one mesh per character (Interchange then builds one skeletal mesh); a part that binds a bone differently (Prince veil) is moved to the shared bind. Legacy gamepad axis dead zones set to 0 (dead zones are radial, in C++). UE project Source/Config/uproject are symlinks to `unreal/` in this repo. In-engine tests replace window screenshots (screencapture sees a black screen on devmac).

- 2026-12-16: 3.2: Prince clip meaning recovered from the AI dump (ACTActionSet(N) in Prince_Bhv_* = act_N), root motion of every clip in `tools/research/clip_motion.py`. Traversal moves the capsule procedurally (flying mode) and plays clips root-locked.

- 2026-12-16: 3.4–3.6: combat, gameplay objects (from AI instance links), collision in all maps, seamless portals. `ue_collision.py` re-runs recognise collision actors by label (object paths are reused).
