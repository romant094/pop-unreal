#!/usr/bin/env python3
"""AI bandwidth extension of the game's 24 kHz sounds to 48 kHz with AudioSR (Phase 4.1).

Runs in its own venv (scratch/venv/audiosr: audiosr 0.0.7, torch/torchaudio 2.2.2, torchvision 0.17.2, numpy 1.23.5,
matplotlib < 3.9, setuptools < 70) on Apple GPU (mps). One file at a time, model loaded once, resumable (skips files
already written). AudioSR fails on clips that are not a multiple of its window, so each clip is padded with silence
to a multiple of 5.12 s and the result is trimmed back to the original duration. Sounds that are not 24 kHz are
copied unchanged (44.1 / 48 kHz are already full band).
Output: OUT_DIR/<same relative path>.wav (48 kHz, mono/stereo as the source), OUT_DIR/_upsample.log (one line per file).

Usage: scratch/venv/audiosr/bin/python tools/upsample_audio.py [SRC_DIR] [OUT_DIR] [--steps 25] [--limit N]
       (defaults extracted/sound/wav -> extracted/sound/wav_48k)
"""
import glob
import os
import shutil
import sys
import time
import wave

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WINDOW = 5.12


def info(path):
    with wave.open(path) as w:
        return w.getframerate(), w.getnframes(), w.getnchannels()


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    src = os.path.join(REPO, args[0] if args else "extracted/sound/wav")
    out = os.path.join(REPO, args[1] if len(args) > 1 else "extracted/sound/wav_48k")
    steps = int(sys.argv[sys.argv.index("--steps") + 1]) if "--steps" in sys.argv else 25
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    files = sorted(glob.glob(os.path.join(src, "**", "*.wav"), recursive=True))
    os.makedirs(out, exist_ok=True)
    todo = []
    copied = 0
    for f in files:
        dst = os.path.join(out, os.path.relpath(f, src))
        if os.path.exists(dst):
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if info(f)[0] != 24000:
            shutil.copy2(f, dst)
            copied += 1
        else:
            todo.append((f, dst))
    todo = todo[:limit]
    print(f"{len(files)} files: {copied} copied (not 24 kHz), {len(todo)} to upsample", flush=True)
    if not todo:
        return
    import numpy as np
    import soundfile as sf
    import audiosr
    model = audiosr.build_model(model_name="basic", device="mps")
    tmp = os.path.join(REPO, "scratch", "asr", "pad.wav")
    os.makedirs(os.path.dirname(tmp), exist_ok=True)
    logf = open(os.path.join(out, "_upsample.log"), "a")
    t0, ok, fail = time.time(), 0, 0
    for i, (f, dst) in enumerate(todo):
        try:
            data, sr = sf.read(f, always_2d=True)
            n = len(data)
            pad = int(np.ceil(n / sr / WINDOW) * WINDOW * sr)
            chans = []
            for c in range(data.shape[1]):
                buf = np.zeros(pad, dtype=np.float32)
                buf[:n] = data[:, c]
                sf.write(tmp, buf, sr)
                y = audiosr.super_resolution(model, tmp, seed=42, guidance_scale=3.5, ddim_steps=steps)
                y = np.asarray(y).reshape(-1)[: n * 2]
                chans.append(y)
            res = np.stack(chans, axis=1)
            peak = np.max(np.abs(res)) or 1.0
            if peak > 1.0:
                res = res / peak
            sf.write(dst, res, 48000, subtype="PCM_16")
            ok += 1
            logf.write(f"ok {os.path.relpath(f, src)} {n / sr:.2f}s\n")
        except Exception as e:  # keep going; the original stays usable
            fail += 1
            logf.write(f"FAIL {os.path.relpath(f, src)} {type(e).__name__}: {e}\n")
        logf.flush()
        if (i + 1) % 50 == 0:
            print(f"{i + 1}/{len(todo)} done, {ok} ok, {fail} failed, {(time.time() - t0) / (i + 1):.1f} s/file", flush=True)
    print(f"upsampled {ok}, failed {fail} in {(time.time() - t0) / 60:.0f} min", flush=True)


if __name__ == "__main__":
    main()
