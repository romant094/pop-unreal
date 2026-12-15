"""Parse every action of an action kit and its track lists; summary + quaternion convention check
against the skeleton's local bone matrices. Usage: anim_stats.py ROOT KIT SKELLIST"""
import collections, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
from anims import AnimError, parse_action, parse_tracklist
from characters import skeleton, scan
ix = Index(sys.argv[1]); kit = ix.get(int(sys.argv[2], 16)); sk = int(sys.argv[3], 16)
gao = {k: ix.get(k) for k in struct.unpack_from(f"<{len(ix.get(sk))//4}I", ix.get(sk))}
bones = skeleton(ix, gao, list(gao))
def qm(q):  # quaternion (x,y,z,w) -> 3x3 rows (column-vector convention)
    x, y, z, w = q
    return [[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)], [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)], [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]
st = collections.Counter(); err = {"q": [], "qT": []}; nfr = []; freqs = collections.Counter(); ntr = collections.Counter()
for ak in struct.unpack_from(f"<{len(kit)//4}I", kit):
    if not ak or ak not in ix.loc: st["empty slot"] += 1; continue
    try: act = parse_action(ix.get(ak))
    except AnimError: st["action fail"] += 1; continue
    st["actions"] += 1
    for it in act["items"]:
        freqs[round(it["freq"], 1)] += 1
        for tk in it["tracklists"][:1]:
            if not tk or tk not in ix.loc: st["no tracklist"] += 1; continue
            try: trs = parse_tracklist(ix.get(tk))
            except (AnimError, struct.error) as e: st["tracklist fail"] += 1; continue
            st["tracklists ok"] += 1; ntr[len(trs)] += 1
            nfr.append(max(sum(e["frames"] for e in t["events"]) for t in trs))
            for t in trs:
                g = t["gizmo"]
                if g < len(bones) and t["events"] and t["events"][0]["rot"] and len(t["events"][0]["rot"]) == 4:
                    R = qm(t["events"][0]["rot"]); m = bones[g]["matrix"]
                    B = [[m[0], m[1], m[2]], [m[4], m[5], m[6]], [m[8], m[9], m[10]]]  # Jade rows = row-vector
                    err["q"].append(max(abs(R[i][j] - B[i][j]) for i in range(3) for j in range(3)))
                    err["qT"].append(max(abs(R[j][i] - B[i][j]) for i in range(3) for j in range(3)))
print(dict(st)); print("freq:", freqs.most_common(5)); print("tracks/list:", ntr.most_common(5))
nfr.sort(); print("frames per anim: min", nfr[0], "median", nfr[len(nfr)//2], "max", nfr[-1])
for k, v in err.items(): v.sort(); print(f"frame0 vs bind, {k}: median {v[len(v)//2]:.3f}, p25 {v[len(v)//4]:.3f}")
