"""Batch import of level glTFs into Unreal: ue_import + ue_materials for each level, in one editor session
(runs inside the editor's Python). Skips levels listed in <repo>/scratch/ue/batch_done.txt; appends one line per level
there ("name<TAB>ok<TAB>summary" or "name<TAB>FAIL<TAB>error").

Headless (tools/ue_run.sh kills the editor after the script, which hangs on exit):
  tools/ue_run.sh /abs/tools/ue_batch.py LOG [--limit N] [NAME ...]
Without names: all extracted/gltf/*.gltf in alphabetical order. --limit N stops after N levels (fresh editor
per chunk keeps memory in check; tools/ue_batch.sh loops over chunks).
"""
import glob
import os
import sys
import time
import traceback

import unreal

TOOLS = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
import ue_import  # noqa: E402
import ue_materials  # noqa: E402

DONE = os.path.join(REPO, "scratch", "ue", "batch_done.txt")


def main(argv):
    limit = None
    if "--limit" in argv:
        i = argv.index("--limit")
        limit = int(argv[i + 1])
        argv = argv[:i] + argv[i + 2:]
    names = argv or [os.path.basename(f)[:-5] for f in sorted(glob.glob(os.path.join(REPO, "extracted/gltf/*.gltf")))]
    os.makedirs(os.path.dirname(DONE), exist_ok=True)
    done = set()
    if os.path.exists(DONE):
        done = {line.split("\t")[0] for line in open(DONE) if line.strip()}
    todo = [n for n in names if n not in done][:limit]
    ms = ue_materials.masters()
    for n in todo:
        t0 = time.time()
        gltf = os.path.join(REPO, "extracted/gltf", n + ".gltf")
        try:
            ue_import.main([gltf])
            st = ue_materials.apply_level(gltf, ms)
            line = f"{n}\tok\t{st['meshes']} meshes, {st['slots']} slots, {st['unmatched']} unmatched, {time.time() - t0:.0f}s"
        except Exception as e:  # keep going: one broken level must not stop the batch
            line = f"{n}\tFAIL\t{type(e).__name__}: {e}".replace("\n", " ")[:300]
            traceback.print_exc()
        with open(DONE, "a") as f:
            f.write(line + "\n")
        unreal.SystemLibrary.collect_garbage()


if __name__ == "__main__":
    main(sys.argv[1:])
