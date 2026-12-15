# Prince of Persia: The Sands of Time → Unreal — asset pipeline

Personal, non-distributed project. Tools are pure Python 3.9 (stdlib only), so nothing has to be installed.

## Layout

| Path | What |
|---|---|
| `game/` | Installed game files (GOG build, Russian). Source of truth, do not modify. |
| `tools/` | Extraction and conversion scripts. |
| `extracted/prince/` | Files from `prince.bf`, LZO-unpacked (`bf.py extract`). |
| `extracted/textures/` | All decodable textures as PNG + `_textures.json`. |
| `extracted/sound/banks/` | Sound banks and streams from `Sound/*.big` (by `.fat` index). |
| `extracted/sound/wav/` | All 1783 sounds as WAV + `_sounds.json` (bank, id, rate, loop). |
| `extracted/levels/` | Each world (`*_wow_*.bin`) as one OBJ + MTL, textures referenced from `../textures/`. |
| `extracted/gltf/` | Each world as glTF 2.0 (`.gltf` + `.bin`, Y-up), used textures in `textures/`: one node per object, shared meshes, materials. **Import this into Unreal.** |
| `extracted/characters/` | Skinned characters as glTF (skeleton, skins, JOINTS/WEIGHTS, animations `act_NNN`), `characters.py`. |
| `extracted/collision/` | Collision per world as glTF, nodes `UCX_<object>`, `collision.py`. |
| `extracted/scene/` | Lights and fog per world as JSON, `scene.py`. |
| `extracted/sound/events/` | Assembled sequences and layered streams + `_events.json`, `sound_events.py`. |
| `extracted/popdata/` | Files from `POPData.BF` (UI DDS, menus, fonts), `popdata.py`. |
| `extracted/video/` | Videos as MP4 (all audio tracks), `videos.py`. |
| `extracted/ai/` | AI link names (`ai_links.py`) and pseudo-code dump of all AI functions (`ai_dump.py`). |
| `extracted/sound/map/` | Which sounds belong to which objects, per world (`sound_map.py`). |
| `docker/` | Wine image attempt (does not work for 32-bit tools on Apple Silicon; kept for reference). |

## Pipeline

```sh
python3 tools/bf.py extract game/prince.bf extracted/prince              # ~25 s
python3 tools/textures.py extracted/prince/ROOT extracted/textures       # ~30 s
python3 tools/level.py extracted/prince/ROOT \
    extracted/prince/ROOT/Bin/0101_Entree_wow_ff02b4f9.bin extracted/levels   # one world, ~2 s
python3 tools/gltf.py extracted/prince/ROOT all extracted/gltf            # all worlds -> glTF
python3 tools/gltf_check.py extracted/gltf/0101_Entree.gltf --preview x.png  # validate + render
python3 tools/sound.py extract extracted/sound/banks extracted/sound/wav  # ~3 s on 14 cores
```

## Formats found (details in each tool's docstring)

1. **`prince.bf`** — Jade `BIG` archive v0x25: header, offset table (offset, key), file table,
   directory table (84-byte entries), data prefixed by u32 size. 3308 files. → `bf.py`
2. **Bin files** — LZO1X chunks `[u32 raw size][u32 packed size][data]`, padded to 2048 bytes.
   Equal sizes = stored. → `lzo.py`
3. **Unpacked Bin** — chain of records `[u32 size][99 C0 FF EE][u32 key][data]`.
   The key is the engine resource ID; shared resources are copied into every world that uses them.
   A key can appear twice (descriptor first, full record later). → `jade.py`
4. **Textures** — magic `0xCAD01234` at +0x18; pixel format at +0x28:
   0 BGRA8888, 1 P8 + BGRA palette record, 5 DXT1, 7 DXT5, 11 AlphaIntensity_4 (4 bpp); file type at +0x0A
   (10 JTX, 1 TGA, 6 raw, 9 animated). 2379 of 2381 exported (+2 animated frame lists). → `textures.py`
5. **Geometry (GEO)** — header `01 00 00 00 07 00 00 00`; points, optional normals, colours,
   UVs, element table (triangles per material index), 16-byte triangles; optional skin block
   (marker `0xC0DE2002`, bones with 4x4 matrix and vertex weights). ~97% of records parse. → `geometry.py`
6. **Game objects (.gao)** — name, 4x4 matrix at name end + 10 (Jade row-vector form),
   reference to GEO + material. → `level.py`
7. **Materials** — type 4: multi-material (list of sub-materials, selected by element index);
   type 5: material with texture layers (first texture used as diffuse). → `level.py`

8. **Sound** — `.fat`/`.big` pairs; banks `.sb0` v0x000A0004 (Ubisoft Dare). In-bank sounds: raw PCM
   16-bit mono, mostly 24 kHz. Streams (`stream.ss0`, `english/stream.ls0`): Ubi IMA ADPCM v5,
   stereo 44.1/48 kHz. 2.2 h in total. → `sound.py`

9. **Skeletons / skins** — skeleton = record of u32 bone `.gao` keys (via an 8-byte pointer record);
   bone parent = first other bone key inside the bone record; skinned mesh `.gao` → GEO (or LOD list, type 8
   record) + palette `n × (bone key, index)`; GEO skin matrices = inverse bind (mesh → bone). → `characters.py`

10. **Animations** — action kit (u32 action keys) → action (u8 items, u8 loop, 50-byte items: 8 track list keys,
   f32 frequency, shape...) → track list (EVE: u16 tracks; track u16 flags, u16 gizmo = bone index or 0xFFFF root,
   u32 in-memory size, events). Interpolation keys: quaternion 4×i16/32767, translation f32[3]. Layout from
   Ray1Map's Jade serializers (github.com/BinarySerializer/Ray1Map). → `anims.py`, `characters.py`

11. **Collision** — ColMap (u8 count, 3 bytes flags, u32 Cob keys) → Cob (u32 material, u8 shape: 1 box, 2 sphere,
   3 cylinder, 5 indexed triangles with elements of i16[3]), in object space. → `collision.py`

12. **Lights / fog** — GRO record type 2: u32 version, u32 bits (light type 0 omni, 1 direct, 2 spot, 3 fog,
   5 ambient + flags), u32 colour, [specular], f32 near, far, cone angles, intensity. Fog = light type 3. → `scene.py`

Coordinates: Jade is Z-up, units ≈ metres. Unreal is Z-up, centimetres → scale by 100 on import.

## Known gaps

- `POPData.BF`: extracted by `popdata.py` (DDS, menus as text); `.mft` fonts not decoded.
- Scripts (AI bytecode, see `docs/scripts.md`), detection zones, `.mft` fonts, random sound groups.
- Objects without a direct GEO reference (e.g. animated/skinned actors that use a skeleton) are not placed.
- Objects parked far away (`z = -2000`, pooled breakables) are dropped by `gltf.py` (`--keep-parked` keeps them).
- glTF: skinned meshes are exported static in bind pose. Vertex colours (baked lighting) are in COLOR_0: per-object
  RLI colours from the .gao visual (0x80 = full bright), else the GEO's own; in Unreal `tools/ue_materials.py`
  assigns master materials that use them (texture × vertex colour × 2). Jade "sub" blend is approximated (Modulate).
