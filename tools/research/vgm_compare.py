"""Compare sound_events.py outputs with vgmstream-cli renders of the same banks (PCM identity / max diff).
Usage: vgm_compare.py BANK_DIR EVENTS_DIR TMP_DIR"""
import collections, json, os, subprocess, sys, wave
from array import array
bank_dir, ev_dir, tmp = sys.argv[1:4]
events = [e for e in json.load(open(os.path.join(ev_dir, "_events.json"))) if e.get("wav")]
def rd(p):
    with wave.open(p, "rb") as w: return w.getnchannels(), array("h", w.readframes(w.getnframes()))
res = collections.Counter(); remarks = []
for bank in sorted({e["bank"] for e in events}):
    out = os.path.join(tmp, bank); os.makedirs(out, exist_ok=True)
    subprocess.run(["vgmstream-cli", "-S", "0", "-i", "-o", os.path.join(out, "?s.wav"), os.path.join(bank_dir, bank + ".sb0")],
                   capture_output=True)
    refs = {}
    for f in os.listdir(out):
        ch, pcm = rd(os.path.join(out, f)); refs.setdefault((ch, len(pcm)), []).append((f, pcm))
    for e in (x for x in events if x["bank"] == bank):
        ch, pcm = rd(os.path.join(ev_dir, e["wav"]))
        best = None
        for (c, n), lst in refs.items():
            if c != ch or abs(n - len(pcm)) > 64 * ch: continue
            for f, r in lst:
                m = min(len(r), len(pcm)); d = max(abs(a - b) for a, b in zip(r[:m:97], pcm[:m:97]))
                if best is None or d < best[0]: best = (d, f, len(r) - len(pcm))
        if best is None: res[e["type"] + " no vgmstream match"] += 1; remarks.append((e["wav"], len(pcm)))
        elif best[0] == 0: res[e["type"] + " identical"] += 1
        else: res[e["type"] + " differs"] += 1; remarks.append((e["wav"], best))
print(dict(res)); print("remarks:", remarks[:6])
