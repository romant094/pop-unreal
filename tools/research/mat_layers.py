#!/usr/bin/env python3
"""Material (MAT_MTT, record type 5) layers: find the layer flags word before each texture key and histogram the
decoded fields (layout from Ray1Map MAT_MTT_MultiTextureMaterial). Prints a summary only.
Usage: mat_layers.py UNPACKED_ROOT"""
import collections, os, struct, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from jade import Index
from textures import is_texture
ix = Index(sys.argv[1])
hdr = collections.Counter(); first = collections.Counter(); ex = []
for k in ix.loc:
    d = ix.get(k)
    if not d or len(d) < 0x20 or struct.unpack_from("<I", d, 0)[0] != 5: continue
    hdr[struct.unpack_from("<I", d, 4)[0]] += 1
    for j in range(8, len(d) - 3, 4):
        v = struct.unpack_from("<I", d, j)[0]
        if v > 0x01000000 and (td := ix.get(v)) is not None and is_texture(td):
            first[j] += 1
            if len(ex) < 3: ex.append((hex(k), d[:j + 8].hex()))
            break
print("record[4] (version?):", hdr.most_common(5)); print("first texture key offset:", first.most_common(6))
for e in ex: print(e)
