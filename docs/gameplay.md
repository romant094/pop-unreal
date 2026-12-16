# Gameplay in Unreal (Phase 3)

The gameplay is written anew in C++ (`unreal/Source/PopUnreal`, symlinked as `Source/` into the UE project
`~/Documents/projects/PopUnreal`, together with `Config/` and the `.uproject`). Original data is used for content
and tuning (meshes, clips, collision, object placement and links), not the original AI code.

## Systems

| System | Files | Data from the original |
|---|---|---|
| Player movement, camera, input | `PopCharacter.*`, `PopMoveMath.h` | clip speeds (walk 0.77, jog 3.25, run 5.17 m/s) |
| Controls menu, remapping | `PopControlsMenu.*`, `PopControlSettings.*` | — (docs/input-and-movement.md) |
| Parkour | `PopTraversal.*` | clip numbers from Prince AI behaviours (`ACTActionSet(N)` = `act_N`) and context kits (Column 225–249, Rope 250–275, Ladder 284–321, Beam 323–346, SwingPole 348–364) |
| Scripted events | `PopGameplayObject.*` (ScriptedEvent), `tools/scene_anims.py`, `tools/ue_scenes.py` | GenericScriptedEvent / sector triggers → linked scene objects (rigid hierarchies with recorded clips: rampart / wall / ceiling breaks, bridges, opening scene guards) exported as rigid-skinned glTF, played once on trigger, pieces' collision off |
| Climbables | `PopGameplayObject.*` (Ladder, Column, Rope, Pole with `SegA`/`SegB`) | `extracted/gameplay/<world>_climb.json` (`tools/climbables.py`: collision game material bits, rope objects) |
| Rewind (Dagger of Time), slow time | `PopRewind.*`, `PopCharacter.cpp` (SlowMotion*) | slow time from Prince_Bhv_BeforeMainTrack: 1 sand tank, time factor −2/s down to 0.4, ≤ 10 s, back up at 2/s |
| Combat, enemies | `PopEnemy.*` (type table), `PopCharacter.cpp` (combat part), `PopAnim.h` | Prince combat clips (AI function 057ccb6e), enemy clips by root motion, enemy types from spawner links |
| Level objects (traps, doors, fountains: drink = full health, sand clouds: refill sand, falling ground: IO_BreakableGround managers shake and drop the touched group of their linked pieces, rewind restores them) | `PopGameplayObject.*` | `extracted/gameplay/<world>.json`: AI model, transform, links (instance vars) |
| Saving | `PopSave.*` | fountains save (slot PopSave: map, place, health, sand), checkpoints / fountains = respawn point after death, `-PopContinue` (play.sh without a map) |
| Map changes | `PopGameInstance.h`, portals | portals and their target maps; maps share world coordinates |
| HUD, tutorial hints | `PopHud.*`, `PopTutorial.h` | Tutorial objects (AI model Tutorial: topic from the name, e.g. `TUT_VertWalling`); hint texts written for the port with the player's current buttons |
| Footsteps, enemy voices | `PopCharacter.cpp` (FootstepTick), `PopEnemy.cpp` (PlayVoice) | `unreal/Config/PopSurfaces.json`, `PopCreatureSounds.json` (`tools/sound_tables.py`); surface physical materials by `ue_collision.py` |

## Pipeline (editor scripts, run headless with `tools/ue_run.sh <script> <log> [args]`)

1. `ue_batch.sh` — import all level glTFs (+ `ue_materials.py` masters/instances).
2. `ue_lighting.py all`, `ue_audio.py`, `ue_music.py` — lights/fog/exposure, sound emitters, soundtrack.
3. `sound_tables.py` (outside UE), then `ue_collision.py all` — game collision (`COL_*`, invisible, complex as simple, physical material per walking surface) and zones.
4. `climbables.py`, `trap_timings.py`, `cut_cameras.py`, `scene_anims.py` (outside UE), `ue_scenes.py`, then `ue_gameplay.py all` — gameplay objects and climbables (run after collision: it tags `COL_*` actors).
5. `ue_input.py`, `ue_characters.py` — input assets, Prince + SandMan_01 (meshes, clips, blend spaces).
6. `ue_pilot.py` — PlayerStart in 0101_Entree; `ue_gym.py` — test map /Game/Maps/Gym.
7. Build C++: `Engine/Build/BatchFiles/Mac/Build.sh PopUnrealEditor Mac Development -Project=<uproject>`.

## Tests

`tools/ue_playtest.sh [MAP] [OUTDIR]` runs the game with a scripted scenario, prints the log lines and saves
in-engine screenshots. `POP_TEST` selects the scenario:

| POP_TEST | Map | Checks |
|---|---|---|
| `-PopAutoTest` (default) | 0101_Entree | idle, stick 0.3 / 0.6 / 1.0 speeds, turn, jump |
| `-PopMenuTest` | any | Controls menu opens, presets and rebinding change the key profile |
| `-PopParkourTest=wallup / climb / side / hang / pole` | Gym | wall run up + fall back, hang + shimmy + climb, wall run along, low ledge, pole swing |
| `-PopParkourTest=fountain` | Gym | Triangle at a sand cloud refills sand, at a fountain restores health |
| `-PopParkourTest=slowmo` | Gym | slow time on (one sand tank), the Prince keeps his speed, off after 10 s |
| `-PopParkourTest=freeze` | Gym | Triangle at a standing creature freezes it (sand wave after 0.35 s), a sword hit shatters it |
| `-PopParkourTest=push` | Gym | Block next to a push block grabs it, push until it hits the spikes, pull back |
| `-PopParkourTest=ladder / column / rope / beam` | Gym | ladder climb + climb out, column climb / slide / orbit / jump off, rope grab + swing + climb + jump off, beam balance walk |
| `-PopParkourTest=rewind` | Gym | rewind returns the recorded path; no rewind without sand |
| `-PopParkourTest=combat` | Gym | block, combos, downed enemy, dagger absorb |
| `-PopParkourTest=objects` | Gym | breakable crate, plate opens linked door |
| `-PopParkourTest=probe -PopTeleport=x,y,z,yaw` | any | run + jump from a given spot (level smoke tests, portals) |

`tools/play.sh [MAP]` starts the game for a manual session (gamepad or keyboard/mouse); without MAP it continues from the last save.

## Known gaps

- Cut-scene cameras: 309 CAMCUT shots (`tools/cut_cameras.py`: camera .gao from the Cam_Zone instance variables, view = local −J or the `_Target` object, shot length = last float); played by 58 cut zones (Sector → CAMCUTMAN manager → shots), fountains, spawners, plates / levers. Shot length: the shot's own float, else its CAMCUTMAN manager's (Cam_InsertManager variables: message ids 110 / 111, camera and target references, optional length), else 2 s (138 shots). Field of view: the camera objects have no camera data of their own (matrix, bounds, AI instance only), so the engine default is used. Shots driven by AI scripts that move the camera over time (Cam_InsertManager ease in / out) play as fixed shots.
- Volleys (PR01_060_ArrowsHail, 0101_Entree_TEC_ShootBoulet_00..03): projectile meshes from the template's GFX parts (`tools/fx_meshes.py`: fire shell + rock; ScriptEvent_Arrow), parameters per shooter from its AI variables (`tools/volleys.py`: rate, target, distance, spread); flight 4.5 s with a 10 m arc is the reading of the launch call (4.5, 10.0). The fireball's smoke trail (GFX_FireBall_Smoke) and the impact dust (the level's GFX_FireBallExplo*_AfterSmoke) are particle emitters (below).
- Characters are lit by the level's dynamic lights and the map's own object ambient (uniform, Jade ×2 light scale); in night scenes such as 9101_FarahRoom their back side stays dark, as the actor lights (e.g. LUM_blueACTORS) shine from one side.
- Particles (`tools/particles.py` → `extracted/fx/_particles.json`, `tools/ue_particles.py`, `PopParticles.*`): 958 Jade particle generators (visual record type 0x0b v23: max count, rate, speed, radius, start / end size, life, 4-key RGBA gradient, material texture + blend) and their 1708 placements in 158 worlds. Simulated on the CPU, drawn as camera-facing quads (instanced plane, per-instance colour; M_PopParticle / M_PopParticleAdd). Placed per map: 670 ambient emitters (waterfall mist, drips, pollen, dust) emit continuously; 400 breakage effects fire when their breakable object (within 4 m) breaks; sand-creature death (PAG_Sandman_Death*) at a dying enemy; volley trail and impact. Not placed: the other AI-triggered effects (638: explosions, flashes, spells, resurrection, sparks) — their triggers are AI calls not ported. Motion is approximate: the generator's drift / damping floats (4 of 19) are not decoded, particles slow down with a fixed damping.
- Scripted events: 18 scene objects / 19 triggers from the data; the visibility switches of other linked objects (decals, smoke FX) and the scenes' sounds are not reproduced; scene pieces have no baked vertex light in the data and are lit by the level lights.
- Trap timings: cycle time and start delay read from each trap's AI instance variables (`tools/trap_timings.py`, interpretation by trap type: last float = cycle, per-trap extra float = delay); motion patterns themselves are approximations; scripted events (rampart break, arrows, cannonballs) and cut-scene
  cameras are not implemented. Tutorial hints are this port's own texts (the original strings are chosen by AI
  scripts); topics for moves the port lacks (vaulting over enemies) show no hint.
- Fast forward power; freeze duration (8 s) is an estimate (it lives in the creatures' AI); mirror light-beam puzzles (the mirrors can be pushed, beams are not simulated); ropes swing without rope physics (the mesh rotates rigidly about its anchor).
- Enemies: 14 types from the spawners' `ACT_<character>` links (sand creatures, guards, scarab swarm, flying sand bird), shared kit layout (idle 000, walk 001, run 003, attacks 050 / 120, hit 023, death 007); health / damage are estimates (the original values are in undecoded AI scripts); at most two attack at once (attack tokens). Spawn count = the spawner's spawn points (2–5). Boss: the Vizier (AI Vizier_Boss) in 9101_FarahRoom (spawner Dbg_Spawner, ACT_Vizier_Fight): close attacks 24 / 25, defend 35 (parries half of the frontal hits), stun 43 as hit reaction, death 45, stays down; health, damage, speed and the parry chance are estimates; his range attack (27 / 44) needs a projectile effect that is not in the extracted data and is not used. Enemy special moves are not ported.
- Sounds: object sounds are resolved and placed (843 of 888); doors, levers, plates and breakables play theirs; random groups play their first variant. Prince footsteps / landings per walking surface (collision game material sound id → physical material → surface bank sw*, `tools/sound_tables.py`); enemy voices per type from their banks, split by length (attack / hurt / death) because the data has no names. Prince sounds are the ids his AI code plays (`sound:f0…` in the AI dump, resolved through the banks): sword hit (combat function, where the hit effect spawns), parried hit (bank prblock), attack shout, death, push. Animation sounds (sword swings, grunts, landings) come from the clips' events (`tools/anim_sounds.py`: AI node type 47 = sound key in the track-list events) as AnimNotify_PlaySound (`ue_anim_sounds.py`, 816 events, surface banks skipped); bank events of type 11 (a reference into another bank by name, e.g. per-level voice banks) are not resolved.

### Sound: random groups, voice banks
- Random groups (bank resource type 10): object sounds get one AmbientSound per variant (tag `rnd:<id>`), APopGameplayObject plays one at random; animation sounds use UPopSoundNotify with all variants (`PopSoundNotify.*`).
- Type-11 bank events (16, all in prince.sb0) are bank-load commands naming another bank (Farah_0N, VVO__*, SEnuch*, Traps1, Menu1 ...): the target bank has no event with that id, so there is nothing to play.
- Voice lines: 102 DistributedSoundBank objects register up to 60 lines each with the main actor under a bank number on init; the per-level manager scripts (GP11..GP81_Manager, Vizier, MagicFountain) play them with `t15845(bank, slot, mode, delay)` from functions reached through their state tables, not from trigger links. Their 540 voice sounds are placed (tag `snd:<bank object>`) but not triggered: the level manager logic is not ported (gap).

### Visual upgrade, stage A (rendering of the existing assets)
- Lumen GI + Lumen reflections, mesh distance fields, virtual shadow maps (`DefaultEngine.ini`).
- Hybrid lighting: lit masters keep `MPC_PopRender.BakedMix` (0.55) of the game's baked vertex light as emissive, the rest is lit by Lumen + the game's lights (characters unchanged: BakedLight 0).
- Surface from the texture itself (no new art): light parallax (BumpOffset on luminance), normal from the luminance gradient, roughness 0.95..0.7 and cavity AO from luminance, specular 0.3 (`ue_materials.py` v7; strengths in MPC_PopRender: NormalStrength 2, Parallax 0.008).
- Game fog -> also volumetric fog (albedo = fog colour); the game's directional lights cast soft shadows (source angle 1.5°), light shafts and volumetric scattering (god rays).
- Post (unbound volume): UE filmic tonemapper (ACES fit), bloom 0.45, SSAO 0.45, Lumen final gather 1.5, vignette 0.25, exposure bias −0.5 EV.
- Before / after: `scratch/ue/upgrade/*_pair.png`, `before_after_A.png` (9101 after is from the room centre, its before is the overview).
- Texture upscaler comparison for the owner's choice: `scratch/ue/upgrade/upscale_compare.png` (Real-ESRGAN x4plus, x4plus-anime, animevideov3, 4x-UltraSharp); not applied until chosen.

### Visual upgrade, stage B
- Nanite: already on for every opaque level mesh (Interchange default; e.g. 176 of 240 in 0101, 230 of 273 in 1101), off only on meshes with translucent slots (Nanite does not draw translucency). Mesh subdivision is not done: without displacement maps it adds no detail.
- Characters: M_Pop_Character (Subsurface Profile, default Burley profile). Character textures are atlases, so a per-pixel skin mask from the texture colour (warm, r > g > b; HLSL custom node) drives subsurface amount, roughness 0.5 / specular 0.4 on skin, 0.9 / 0.25 on cloth and leather. Scene objects keep the level masters.
- Warm grade (owner): `WARM` 0.75 in ue_lighting.py — sky light and fog colours blended 75 % (fog up to 100 %) toward warm sand of the same brightness, white balance 6500 + 1400·WARM K, warm shadow / midtone gains, saturation 1.05. Comparison: `scratch/ue/upgrade/cool_vs_warm.png` (left stage A, right warm). Blue areas that remain are the game's own coloured lights (e.g. 0101).
