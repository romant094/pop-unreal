"""Compare two geometry.py versions over all GEO records: parse success and identical output.
Usage: geo_compare.py ROOT OLD_GEOMETRY_PY"""
import importlib.util, os, struct, sys, collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
import geometry as new
spec = importlib.util.spec_from_file_location("old", sys.argv[2]); old = importlib.util.module_from_spec(spec); spec.loader.exec_module(old)
ix = Index(sys.argv[1]); c = collections.Counter()
for k in ix.loc:
    d = ix.get(k)
    if not new.is_geometry(d): continue
    try: a = old.parse_geometry(d)
    except Exception: a = None
    try: b = new.parse_geometry(d)
    except Exception: b = None
    if a is None and b is None: c["both fail"] += 1
    elif a is None: c["fixed"] += 1
    elif b is None: c["BROKEN"] += 1
    else:
        same = all(a[x] == b[x] for x in ("points", "normals", "colors", "uvs", "elements"))
        c["same" if same else "CHANGED"] += 1
print(dict(c))
diff = collections.Counter(); ex = []
for k in ix.loc:
    d = ix.get(k)
    if not new.is_geometry(d): continue
    try: a = old.parse_geometry(d); b = new.parse_geometry(d)
    except Exception: continue
    fs = [x for x in ("points", "normals", "colors", "uvs", "elements") if a[x] != b[x]]
    if fs:
        diff[tuple(fs)] += 1
        def sane(g):  # normals unit length share
            n = g["normals"] or []
            return round(sum(1 for v in n if abs(sum(c*c for c in v) - 1) < 0.05) / max(len(n), 1), 2)
        h = struct.unpack_from("<11I", d, 0)
        if len(ex) < 4: ex.append((f"{k:08x}", hex(h[2]), h[4], h[5], h[6], fs, "unit-normals old/new", sane(a), sane(b)))
print("changed fields:", dict(diff)); print(ex)
