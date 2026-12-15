# Phase 1 completion: tasks for devmac Claude

Goal: close every open item of Phase 1 in `PLAN.md`. Work in this order; each item ends with
a PLAN.md update (status + log line), a commit and `git push`. Never add Co-Authored-By.
Same rules as `docs/devmac-setup.md`: do not touch `game/`, outputs to `extracted/`, temporary files
to `scratch/`, never access Apple Notes. Reports and questions to the owner in Russian, informal "ты".
You may install anything you need with Homebrew/uv. Prefer stdlib Python for tools in `tools/`
(they must also run on the main Mac without installs); external tools are fine for verification.
Ask the owner only when truly blocked; otherwise decide, note the decision in PLAN.md, continue.
Task 2.2 (master material) waits until Phase 1 is done.

## 1. glTF exporter fixes (item 1.6), found during the UE import

1. Textures inside the glTF folder: UE 5.9 rejects `../textures/` URIs. Write all levels into
   `extracted/gltf/` with one shared subfolder `extracted/gltf/textures/` (copy the used PNGs),
   URI `textures/<key>.png`. Then `ue_import.py` no longer needs the staging copy; simplify it.
2. Bake the Z-up -> Y-up conversion into vertex data and node matrices instead of a rotated root node,
   so actors in UE get no -90 degree roll. Keep transforms exact (`gltf_check.py` preview must stay
   pixel-identical; update the checker if needed).
3. Drop `_parked` objects by default (`--keep-parked` to export them).
4. Re-export all 337 worlds, run `gltf_check.py` on all, re-run the 0101_Entree UE import, confirm.

## 2. Skeletons and skinning (1.8)
GEO skin blocks are already parsed (`geometry.py`: bone index, 4x4 matrix, vertex weights).
Find the skeleton records (bone hierarchy, names, bind pose) that the .gao actors reference
(Prince, enemies, Farah). Export skinned characters as glTF with `skins`, joints, inverse bind
matrices, JOINTS_0/WEIGHTS_0 (max 4 weights, normalised). Verify in Blender (headless script:
import, check bone count, render a frame). Output `extracted/characters/`.

## 3. Animations (1.9)
Find the animation records (Jade: action kits / anim tracks with compressed keys). Decode at least
the Prince's locomotion set; export as glTF animations on the skeleton from step 2. Verify by
rendering a few frames in Blender. Document the format in the tool docstring and README.

## 4. Collision (1.10)
Find collision data (Jade COL/cob records attached to .gao). Export as separate meshes
(`UCX_`-style naming or a separate glTF per level) for Unreal collision.

## 5. Lights, fog, sky (1.11)
Find light objects (.gao with light data), fog and sky parameters per world. Export to JSON per
level (`extracted/scene/<level>.json`: type, colour, intensity, radius, transform; fog colour/start/end).

## 6. Sound (1.12)
Map sound resources to objects/events where the data allows (which bank and sound plays where).
Assemble layered/segmented sound events the way vgmstream does (compare with vgmstream output).

## 7. Textures and POPData (1.3, 1.13)
Decode texture format 11 (57 textures, 4bpp, probably swizzled or paletted) and the 4 odd records.
Parse `game/POPData.BF` (menus, fonts) at least to the file level.

## 8. Scripts / AI (1.14) — research only
Describe what the AI/script data is (Jade AI models, triggers, waypoints), how much there is,
and recommend: decode or rewrite in Blueprints. Write the findings to `docs/scripts.md`.

## 9. Videos (1.15)
Convert `game/Video/*.int` (Bink) with ffmpeg to MP4 (H.264) in `extracted/video/`.

## Final report
`scratch/phase1-report.md` (Russian): per item done / partial / not possible, numbers, problems.

## Token economy (owner's rule, applies to everything)
- Do the work with scripts, not by reading data in the chat. Every probe of a format is a script in
  `tools/research/` that runs over all records and prints a short summary (counts, histograms,
  2-3 examples), never full dumps.
- Cap every command output: `| head -40`, `--limit`, summaries. No `cat` of big files, no long hex dumps
  (max 256 bytes per look).
- Batch jobs (export, re-export, checks) run in one command and print only totals and failures.
- Screenshots and renders: downscale to max 1200 px before looking; look only when a check needs it.
- Reuse existing tools (`jade.py`, `geometry.py`, ...) instead of re-deriving formats.
- Do not re-read files you already know; read only the needed line ranges.
