"""Rank actions of a kit by root-motion speed (gizmo 0xFFFF translation) to spot locomotion.
Usage: root_motion.py ROOT KIT [--limit N]"""
import os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
import anims
ix = Index(sys.argv[1]); kit = ix.get(int(sys.argv[2], 16))
lim = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 15
rows = []
for ai, ak in enumerate(struct.unpack_from(f"<{len(kit)//4}I", kit)):
    if not ak or ak not in ix.loc: continue
    act = anims.parse_action(ix.get(ak))
    for ii, it in enumerate(act["items"]):
        c = anims.clip(anims.parse_tracklist(ix.get(it["tracklists"][0])), it["freq"])
        r = c.get(0xFFFF, {"pos": []})["pos"]
        if len(r) < 2: continue
        (t0, p0), (t1, p1) = r[0], r[-1]
        dist = sum((a - b) ** 2 for a, b in zip(p0, p1)) ** 0.5; dur = max(t1 - t0, 1e-6)
        rows.append((dist / dur, ai, ii, dur, dist, act["loop"], len(act["items"]), [round(x, 2) for x in p1]))
if "--loco" in sys.argv:  # looped, horizontal, walking/running speeds
    rows = [r for r in rows if r[5] != 255 and abs(r[7][2]) < 0.15 and 0.5 < r[0] < 9]
rows.sort(reverse=True)
print(f"{len(rows)} clips with root translation")
for sp, ai, ii, dur, dist, loop, n, p1 in rows[:lim]:
    print(f"act_{ai:03d}_{ii} speed {sp:5.2f} m/s dur {dur:4.2f}s dist {dist:5.2f} loop={loop} items={n} end={p1}")
