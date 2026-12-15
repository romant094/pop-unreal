#!/usr/bin/env python3
"""Regression check of all extracted data. Prints one line per check (OK / FAIL / WARN) and a total; exit 1 on FAIL.

Checks (fast by default; --full adds vgmstream comparison and Blender import):
  levels / characters / collision glTF: every file passes gltf_check.py, file counts
  reference previews: SHA-256 of gltf_check previews for a few levels == tools/verify_expected.json
  textures: status counts from extracted/textures/_textures.json
  sound: WAV count, assembled events count, sound map size
  video: every .int has an .mp4 with the same duration (±0.2 s) and the same number of audio tracks
  AI dump / fonts / popdata: counts
Expected numbers live in tools/verify_expected.json; `--update` rewrites them from the current state
(only after a change was reviewed).

Usage: verify.py [--full] [--update] [--root .]
"""
import glob
import hashlib
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXP = os.path.join(ROOT, "tools", "verify_expected.json")
PREVIEW_LEVELS = ["0101_Entree", "0101_Porte", "0102_Remparts", "ULD25_Background", "3301_Reservoir"]


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, cwd=ROOT, **kw)


def gltf_dir(sub):
    files = sorted(glob.glob(os.path.join(ROOT, "extracted", sub, "*.gltf")))
    bad = [os.path.basename(f) for f in files if run([sys.executable, "tools/gltf_check.py", f]).returncode]
    return {"files": len(files), "failed": len(bad)}, bad[:5]


def preview_hashes():
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        for lv in PREVIEW_LEVELS:
            g = os.path.join(ROOT, "extracted", "gltf", lv + ".gltf")
            if not os.path.exists(g):
                continue
            png = os.path.join(tmp, lv + ".png")
            run([sys.executable, "tools/gltf_check.py", g, "--preview", png])
            if os.path.exists(png):
                out[lv] = hashlib.sha256(open(png, "rb").read()).hexdigest()[:16]
    return out


def probe(f):
    r = run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "csv=p=0", f])
    vals = r.stdout.split()
    dur = next((float(x) for x in vals if x[:1].isdigit()), 0.0)
    return dur, sum(1 for x in vals if x == "audio")


def collect(full):
    st, notes = {}, {}
    for sub in ("gltf", "characters", "collision"):
        st[sub], notes[sub] = gltf_dir(sub)
    st["previews"] = preview_hashes()
    try:
        tex = json.load(open(os.path.join(ROOT, "extracted/textures/_textures.json")))
        tex = tex if isinstance(tex, list) else tex.get("textures", tex)
        c = {}
        for e in tex:
            k = e["status"].split(":")[0]
            c[k] = c.get(k, 0) + 1
        st["textures"] = c
    except OSError:
        st["textures"] = None
    st["sound"] = {
        "wav": len(glob.glob(os.path.join(ROOT, "extracted/sound/wav/**/*.wav"), recursive=True)),
        "events_wav": len(glob.glob(os.path.join(ROOT, "extracted/sound/events/*/*.wav"))),
        "map_worlds": len(glob.glob(os.path.join(ROOT, "extracted/sound/map/*.json"))) - 1,
    }
    vids, vbad = 0, []
    for src in sorted(glob.glob(os.path.join(ROOT, "game/Video/*.int"))):
        dst = os.path.join(ROOT, "extracted/video", os.path.basename(src)[:-4] + ".mp4")
        vids += 1
        if not os.path.exists(dst):
            vbad.append(os.path.basename(dst) + " missing")
            continue
        (d1, a1), (d2, a2) = probe(src), probe(dst)
        if abs(d1 - d2) > 0.2 or a1 != a2:
            vbad.append(f"{os.path.basename(dst)} {d1:.1f}/{d2:.1f}s {a1}/{a2} tracks")
    st["video"] = {"files": vids, "mismatch": len(vbad)}
    notes["video"] = vbad[:5]
    st["ai_dump"] = len(glob.glob(os.path.join(ROOT, "extracted/ai/dump/*/*.txt")))
    st["fonts"] = len(glob.glob(os.path.join(ROOT, "extracted/popdata/fonts_decoded/*.png")))
    st["popdata"] = sum(len(f) for _, _, f in os.walk(os.path.join(ROOT, "extracted/popdata/menu"))) + 2
    st["scene_json"] = len(glob.glob(os.path.join(ROOT, "extracted/scene/*.json")))
    if full:
        r = run([sys.executable, "tools/research/vgm_compare.py", "extracted/sound/banks", "extracted/sound/events",
                 os.path.join(tempfile.gettempdir(), "pop_vgm")])
        st["vgmstream"] = r.stdout.strip().splitlines()[0] if r.stdout else r.stderr[-200:]
        b = run(["/Applications/Blender.app/Contents/MacOS/Blender", "-b", "-P", "tools/blender_check.py", "--",
                 "extracted/characters", tempfile.gettempdir()])
        st["blender"] = next((l for l in b.stdout.splitlines() if l.startswith("CHECK TOTAL")), "no output")
    return st, notes


def main():
    full, update = "--full" in sys.argv, "--update" in sys.argv
    st, notes = collect(full)
    if update:
        json.dump(st, open(EXP, "w"), indent=1, sort_keys=True)
        print(f"expected values written to {EXP}")
        return
    exp = json.load(open(EXP)) if os.path.exists(EXP) else {}
    fails = 0
    for k, v in st.items():
        e = exp.get(k)
        hard = (isinstance(v, dict) and (v.get("failed") or v.get("mismatch")))
        if hard:
            status = "FAIL"
        elif e is None:
            status = "NEW "
        elif e == v:
            status = "OK  "
        elif k in ("vgmstream", "blender"):
            status = "OK  " if ("differs" not in str(v) and "import_fail=0" in str(v) or "identical" in str(v)) else "FAIL"
        else:
            status = "FAIL"
        fails += status == "FAIL"
        extra = f"  expected {e}" if status == "FAIL" and e is not None else ""
        bad = f"  {notes.get(k)}" if notes.get(k) else ""
        print(f"{status} {k:12s} {v}{extra}{bad}")
    print(f"{'FAILED' if fails else 'ALL OK'}: {fails} failing checks")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
