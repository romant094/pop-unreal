"""Detect the language of every audio track of multi-track videos with whisper.cpp, ONE track at a time
(nice, 4 threads). Prints one line per track: file, track, language (+probability), 15 s transcript snippet.
Usage: video_lang.py VIDEO_DIR MODEL TMP_DIR"""
import glob, os, re, subprocess, sys
vdir, model, tmp = sys.argv[1:4]; os.makedirs(tmp, exist_ok=True)
for f in sorted(glob.glob(os.path.join(vdir, "*.mp4"))):
    tracks = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                             "-of", "csv=p=0", f], capture_output=True, text=True).stdout.split()
    if len(tracks) < 2: continue
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f],
                               capture_output=True, text=True).stdout)
    start = dur / 3
    for t in range(len(tracks)):
        wav = os.path.join(tmp, "clip.wav")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.1f}", "-t", "30", "-i", f, "-map", f"0:a:{t}",
                        "-ac", "1", "-ar", "16000", wav], check=True)
        det = subprocess.run(["nice", "-n", "10", "whisper-cli", "-m", model, "-t", "4", "-l", "auto", "-dl", "-f", wav],
                             capture_output=True, text=True)
        m = re.search(r"auto-detected language: (\w+) \(p = ([0-9.]+)\)", det.stdout + det.stderr)
        lang = f"{m.group(1)} p={float(m.group(2)):.2f}" if m else "?"
        tr = subprocess.run(["nice", "-n", "10", "whisper-cli", "-m", model, "-t", "4", "-l", m.group(1) if m else "auto",
                             "-d", "15000", "-np", "-nt", "-f", wav], capture_output=True, text=True).stdout
        print(f"{os.path.basename(f)} track {t}: {lang} | {' '.join(tr.split())[:90]}", flush=True)
