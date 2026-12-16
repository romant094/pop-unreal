#!/usr/bin/env python3
"""4x texture upscale with 4x-UltraSharp (the owner's choice from scratch/ue/upgrade/upscale_compare.png).

Runs in the AudioSR venv (torch + spandrel, Apple GPU "mps"); model file scratch/dl/sr/4x-UltraSharp.pth
(huggingface.co/lokCX/4x-Ultrasharp). RGB goes through the model in 256 px tiles with a 16 px overlap (low memory,
no seams); alpha (masks, cut-outs) is resized with Lanczos so the game's alpha test values stay put.
Jobs: SRC_DIR/*.png -> DST_DIR/<same name>; files already in DST_DIR are skipped (resumable). One process, one
image at a time. Defaults: extracted/gltf/textures -> extracted/textures_x4 (levels; tools/ue_textures_x4.py
imports from there) and extracted/characters/textures -> extracted/textures_x4_characters.

Usage: scratch/venv/audiosr/bin/python -I tools/upscale_ultrasharp.py [SRC_DIR DST_DIR]
"""
import glob
import os
import sys
import time

import numpy as np
import spandrel
import torch
from PIL import Image

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TILE, PAD = 256, 16


def upscale(model, rgb):
    h, w, _ = rgb.shape
    out = np.zeros((h * 4, w * 4, 3), np.float32)
    for y in range(0, h, TILE):
        for x in range(0, w, TILE):
            y0, x0 = max(0, y - PAD), max(0, x - PAD)
            y1, x1 = min(h, y + TILE + PAD), min(w, x + TILE + PAD)
            t = torch.from_numpy(rgb[y0:y1, x0:x1]).permute(2, 0, 1)[None].to("mps")
            with torch.no_grad():
                r = model(t).clamp(0, 1)[0].permute(1, 2, 0).cpu().numpy()
            ty, tx = (y - y0) * 4, (x - x0) * 4
            hh, ww = min(TILE, h - y) * 4, min(TILE, w - x) * 4
            out[y * 4:y * 4 + hh, x * 4:x * 4 + ww] = r[ty:ty + hh, tx:tx + ww]
    return out


def main(argv):
    pairs = [(argv[0], argv[1])] if len(argv) >= 2 else [
        (os.path.join(REPO, "extracted", "characters", "textures"), os.path.join(REPO, "extracted", "textures_x4_characters")),
        (os.path.join(REPO, "extracted", "gltf", "textures"), os.path.join(REPO, "extracted", "textures_x4"))]
    model = spandrel.ModelLoader().load_from_file(os.path.join(REPO, "scratch", "dl", "sr", "4x-UltraSharp.pth")).to("mps").eval()
    for src, dst in pairs:
        os.makedirs(dst, exist_ok=True)
        files = sorted(glob.glob(os.path.join(src, "*.png")))
        done = fail = 0
        t0 = time.time()
        for i, f in enumerate(files):
            o = os.path.join(dst, os.path.basename(f))
            if os.path.exists(o):
                continue
            try:
                im = Image.open(f)
                has_a = im.mode in ("RGBA", "LA") or "transparency" in im.info
                im = im.convert("RGBA")
                arr = np.asarray(im, dtype=np.float32) / 255
                rgb = upscale(model, np.ascontiguousarray(arr[..., :3]))
                res = Image.fromarray((rgb * 255 + 0.5).astype(np.uint8), "RGB")
                if has_a:
                    res.putalpha(im.getchannel("A").resize(res.size, Image.LANCZOS))
                res.save(o + ".tmp.png")
                os.replace(o + ".tmp.png", o)
                done += 1
            except Exception as e:  # keep going; the original stays in use for this one
                fail += 1
                print(f"FAIL {os.path.basename(f)}: {e}", flush=True)
            if (i + 1) % 50 == 0:
                print(f"{i + 1}/{len(files)} done {done} failed {fail} {(time.time() - t0) / max(done, 1):.2f} s/file", flush=True)
        print(f"{src} -> {dst}: upscaled {done}, failed {fail}, {time.time() - t0:.0f} s", flush=True)


if __name__ == "__main__":
    main(sys.argv[1:])
