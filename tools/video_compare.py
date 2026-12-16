#!/usr/bin/env python3
"""Cut-scene enhancement comparison for the owner's choice (nothing is applied to the videos).

Clips (5 s each, 640x346 @ 30000/1001): dark scene, face close-up, motion. Variants, all exactly x4 = 2560x1384
(no extra Lanczos): Real-ESRGAN x4plus, x4plus-anime, realesr-animevideov3 x4, Real-CUGAN x4 (models-se, no
denoise), and Real-ESRGAN x4plus on Bink-cleaned frames (ffmpeg deblock + hqdn3d). Frame interpolation: RIFE v4.6
to 60000/1001, in both orders on the x4plus variant (RIFE -> ESRGAN = ESRGAN on 2x frames; ESRGAN -> RIFE = RIFE at
2560x1384). Measures: seconds per frame of every step (-> estimate for all videos), temporal flicker = mean luma
change between consecutive frames (at source size) relative to the source (1.00 = as stable as the source).
Output in scratch/ue/upgrade/video_compare/: <clip>_grid.mp4 (labelled 3x2 preview, 1280x692 panels), <clip>_<variant>.png
(one full-size frame per variant), <clip>_rife_<order>.mp4 (2560x1384, 60000/1001, Russian track = a:0), report.md.
Heavy: run alone (GPU). Binaries in scratch/dl (Real-ESRGAN, Real-CUGAN, RIFE ncnn-vulkan, macOS).

Usage: scratch/venv/audiosr/bin/python -I tools/video_compare.py
"""
import glob
import json
import os
import shutil
import subprocess
import time

import numpy as np
from PIL import Image, ImageDraw, ImageFont

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, "scratch", "ue", "upgrade", "video_compare")
WORK = os.path.join(REPO, "scratch", "video_work")
DL = os.path.join(REPO, "scratch", "dl")
ESRGAN = os.path.join(DL, "esrgan", "realesrgan-ncnn-vulkan")
CUGAN = os.path.join(DL, "cugan", "realcugan-ncnn-vulkan-20220728-macos", "realcugan-ncnn-vulkan")
RIFE_DIR = os.path.join(DL, "rife", "rife-ncnn-vulkan-20221029-macos")
CLIPS = [("dark", "cine_820", 133.0), ("face", "cine_110", 73.0), ("motion", "cine_010", 66.0)]
FPS_IN, FPS_OUT = "30000/1001", "60000/1001"
CLEAN = "deblock=filter=strong:block=8,hqdn3d=2:1.5:3:3"
VARIANTS = [("x4plus", "Real-ESRGAN x4plus"), ("x4plus_anime", "Real-ESRGAN x4plus-anime"),
            ("animevideov3", "realesr-animevideov3 x4"), ("cugan", "Real-CUGAN x4 (se)"),
            ("clean_x4plus", "deblock+hqdn3d -> x4plus")]
TOTAL_S = 1288.67  # all 52 videos (21.5 min)
TIMES = {}


def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def timed(key, n, cmd):
    t = time.time()
    run(cmd)
    TIMES.setdefault(key, []).append((time.time() - t) / max(n, 1))


def frames(d):
    return sorted(glob.glob(os.path.join(d, "*.png")))


def upscale(var, src, dst):
    os.makedirs(dst, exist_ok=True)
    n = len(frames(src))
    if var == "cugan":
        timed(var, n, [CUGAN, "-i", src, "-o", dst, "-s", "4", "-n", "0", "-t", "128", "-m",
                       os.path.join(os.path.dirname(CUGAN), "models-se")])
    else:
        model = {"x4plus": "realesrgan-x4plus", "clean_x4plus": "realesrgan-x4plus", "x4plus_anime": "realesrgan-x4plus-anime",
                 "animevideov3": "realesr-animevideov3-x4"}[var]
        timed(var if var != "clean_x4plus" else "x4plus", n,
              [ESRGAN, "-i", src, "-o", dst, "-n", model, "-t", "128", "-m", os.path.join(DL, "esrgan", "models")])


def rife(key, src, dst):
    os.makedirs(dst, exist_ok=True)
    n = len(frames(src))
    timed(key, 2 * n, [os.path.join(RIFE_DIR, "rife-ncnn-vulkan"), "-i", src, "-o", dst, "-m",
                       os.path.join(RIFE_DIR, "rife-v4.6"), "-n", str(2 * n)])


def flicker(d, size=(640, 346)):
    prev, diffs = None, []
    for f in frames(d):
        y = np.asarray(Image.open(f).convert("L").resize(size, Image.BOX), np.float32)
        if prev is not None:
            diffs.append(np.abs(y - prev).mean())
        prev = y
    return float(np.mean(diffs)) if diffs else 0.0


def main():
    os.makedirs(OUT, exist_ok=True)
    font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", 28)
    report = {}
    for tag, video, start in CLIPS:
        w = os.path.join(WORK, tag)
        shutil.rmtree(w, ignore_errors=True)
        os.makedirs(os.path.join(w, "src"))
        os.makedirs(os.path.join(w, "clean"))
        vin = os.path.join(REPO, "extracted", "video", video + ".mp4")
        run(["ffmpeg", "-v", "error", "-ss", str(start), "-t", "5", "-i", vin, "-vsync", "0", os.path.join(w, "src", "%04d.png")])
        run(["ffmpeg", "-v", "error", "-ss", str(start), "-t", "5", "-i", vin, "-vf", CLEAN, "-vsync", "0",
             os.path.join(w, "clean", "%04d.png")])
        run(["ffmpeg", "-v", "error", "-y", "-ss", str(start), "-t", "5", "-i", vin, "-map", "0:a:0", "-c:a", "aac",
             os.path.join(w, "audio.m4a")])
        base = flicker(os.path.join(w, "src"))
        rep = {"source_flicker": round(base, 3)}
        for var, _ in VARIANTS:
            upscale(var, os.path.join(w, "clean" if var == "clean_x4plus" else "src"), os.path.join(w, var))
            rep[var] = round(flicker(os.path.join(w, var)) / base, 3)
            mid = frames(os.path.join(w, var))[len(frames(os.path.join(w, var))) // 2]
            shutil.copy(mid, os.path.join(OUT, f"{tag}_{var}.png"))
        shutil.copy(frames(os.path.join(w, "src"))[len(frames(os.path.join(w, "src"))) // 2], os.path.join(OUT, f"{tag}_source.png"))
        # interpolation, both orders, on the x4plus variant
        rife("rife_640", os.path.join(w, "src"), os.path.join(w, "rife_src"))
        upscale("x4plus", os.path.join(w, "rife_src"), os.path.join(w, "rife_then_esrgan"))
        rife("rife_2560", os.path.join(w, "x4plus"), os.path.join(w, "esrgan_then_rife"))
        for order in ("rife_then_esrgan", "esrgan_then_rife"):
            rep[order] = round(flicker(os.path.join(w, order)) / base * 2, 3)  # half the motion per step at 2x fps
            run(["ffmpeg", "-v", "error", "-y", "-framerate", FPS_OUT, "-i", os.path.join(w, order, "%08d.png"),
                 "-i", os.path.join(w, "audio.m4a"), "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-crf", "16",
                 "-pix_fmt", "yuv420p", "-r", FPS_OUT, "-c:a", "copy", "-shortest",
                 os.path.join(OUT, f"{tag}_rife_{order}.mp4")])
        # labelled 3x2 grid preview (source upscaled x2 by nearest only for display)
        g = os.path.join(w, "grid")
        os.makedirs(g)
        panels = [("source (nearest)", "src")] + [(lab, var) for var, lab in VARIANTS]
        lists = {d: frames(os.path.join(w, d)) for _, d in panels}
        for i in range(min(len(v) for v in lists.values())):
            canvas = Image.new("RGB", (1280 * 3, 692 * 2))
            dr = ImageDraw.Draw(canvas)
            for j, (lab, d) in enumerate(panels):
                im = Image.open(lists[d][i]).convert("RGB")
                im = im.resize((1280, 692), Image.NEAREST if d == "src" else Image.BOX)
                x, y = j % 3 * 1280, j // 3 * 692
                canvas.paste(im, (x, y))
                dr.rectangle((x, y, x + 520, y + 40), fill=(0, 0, 0))
                dr.text((x + 8, y + 4), lab, fill="white", font=font)
            canvas.save(os.path.join(g, f"{i:04d}.png"))
        run(["ffmpeg", "-v", "error", "-y", "-framerate", FPS_IN, "-i", os.path.join(g, "%04d.png"),
             "-i", os.path.join(w, "audio.m4a"), "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-crf", "18",
             "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest", os.path.join(OUT, f"{tag}_grid.mp4")])
        report[tag] = rep
        print(tag, rep, flush=True)
    n_frames = TOTAL_S * 30000 / 1001
    est = {k: round(sum(v) / len(v), 3) for k, v in TIMES.items()}
    hours = {f"{k} (all videos)": round(s * n_frames / 3600, 1) for k, s in est.items() if not k.startswith("rife")}
    hours["RIFE->ESRGAN x4plus (all)"] = round((est["rife_640"] * 2 + est["x4plus"] * 2) * n_frames / 3600, 1)
    hours["ESRGAN x4plus->RIFE (all)"] = round((est["x4plus"] + est["rife_2560"] * 2) * n_frames / 3600, 1)
    json.dump({"flicker_vs_source": report, "seconds_per_frame": est, "hours_estimate": hours},
              open(os.path.join(OUT, "report.json"), "w"), indent=1)
    print(json.dumps({"seconds_per_frame": est, "hours_estimate": hours}, indent=1))


if __name__ == "__main__":
    main()
