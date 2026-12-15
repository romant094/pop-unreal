#!/usr/bin/env python3
"""Convert game/Video/*.int (Bink 1, 'BIKi') to MP4 (H.264 + AAC) with ffmpeg. Keeps every audio track
(cinematics carry 5 language tracks; Russian GOG build: 0 ru, 1 fr, 2 es, 3 it, 4 de - detected with whisper.cpp
large-v3, tools/research/video_lang.py). 5-track files get language tags, Russian is the default track.
Prints totals and failures only.

Usage: videos.py VIDEO_DIR OUT_DIR [-j 4] [--crf 18]
"""
import argparse
import glob
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor

LANGS = ["rus", "fre", "spa", "ita", "ger"]


def convert(src, out, crf):
    dst = os.path.join(out, os.path.splitext(os.path.basename(src))[0] + ".mp4")
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", src, "-map", "0:v:0", "-map", "0:a?",
           "-c:v", "libx264", "-preset", "slow", "-crf", str(crf), "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"]
    na = len(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                             "-of", "csv=p=0", src], capture_output=True, text=True).stdout.split())
    if na == len(LANGS):
        for i, lang in enumerate(LANGS):
            cmd += [f"-metadata:s:a:{i}", f"language={lang}", f"-disposition:a:{i}", "default" if i == 0 else "0"]
    cmd.append(dst)
    r = subprocess.run(cmd, capture_output=True, text=True)
    return src, dst, r.returncode, r.stderr.strip().splitlines()[-1:] if r.stderr else []


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("out")
    ap.add_argument("-j", type=int, default=4)
    ap.add_argument("--crf", type=int, default=18)
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    files = sorted(glob.glob(os.path.join(a.src, "*.int")))
    ok, fail, warn = 0, [], 0
    with ThreadPoolExecutor(a.j) as ex:
        for src, dst, rc, err in ex.map(lambda f: convert(f, a.out, a.crf), files):
            if rc == 0 and os.path.exists(dst) and os.path.getsize(dst) > 0:
                ok += 1
                warn += bool(err)
            else:
                fail.append((os.path.basename(src), err))
    print(f"{ok}/{len(files)} converted, {warn} with ffmpeg warnings, failed: {fail[:5]}")


if __name__ == "__main__":
    main()
