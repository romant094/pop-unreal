#!/usr/bin/env python3
"""Jade animations (PoP: The Sands of Time PC): action kits, actions, track lists -> parsed keys.

Format (binary data, Jade "Montreal" branch; structure names as in Ray1Map's Jade serializers):
  Action kit   record = u32[n] action keys (0 = empty slot). Referenced from the character .gao.
  Action       u8 item count, u8 loop item, items x 50 bytes:
                 u32 track list keys[8] (first used), f32 frequency (frames per second, usually 15... 60),
                 u32 transitions, u32 shape key, u8 repetition, u8 blend frames, u8 frequency, u8 custom,
                 u16 design flags.
  Track list   u16 track count, u16 flags, tracks:
  Track        u16 flags, u16 gizmo, u32 data length (= events x key struct size in memory, NOT the
               stored size: events are packed, so the stream must be parsed sequentially);
               if flags & 0x8000 (anims) and flags & 0x3F00 == 0: i32 type; if not anims: u32 object key;
               u32 event count, events.
               flags: 0x200 under256 (event frame count is u8), 0x800 same flags, 0x1000 same type,
               0x2000 same size (only event 0 stores flags/type/size).
  Event        u8/u16 frame count (duration until the next event), [u16 flags: 6 bits basic, 5 bits type,
               5 bits other] (event 0 or not same-flags); type 2 = interpolation key.
  Interp. key  [u16 struct size] [u16 key type] (event 0 or not same-size/same-type), then by key type:
                 0x10 rotation quaternion: 4 x i16 (x, y, z, w) / 32767
                 0x04 rotation matrix: 3x3 f32 (+pad)
                 key type & 3 == 1: f32[3] translation; 2: two vectors; 3: three vectors (last = value)
                 0x08 time: u32 n, f32[2n-1] (only if bytes remain in the struct)
               type 1 AI function: u32 n + n x 8 bytes; type 4 morph key: 24 bytes; 0, 8, 16: no data.

Library use: parse_tracklist(data) -> list of tracks {flags, gizmo, events:[{frames, rot, pos}]}.
CLI: anims.py ROOT TRACKLIST_KEY   (prints a summary)
"""
import struct
import sys

T_ANIMS, T_UNDER256, T_SAMEFLAGS, T_SAMETYPE, T_SAMESIZE = 0x8000, 0x200, 0x800, 0x1000, 0x2000
K_TRANS0, K_TRANS1, K_ROTMAT, K_TIME, K_ROTQ = 0x1, 0x2, 0x4, 0x8, 0x10


class AnimError(ValueError):
    pass


def parse_action(d):
    """-> {'items': [{'tracklists': [keys], 'freq': f32, 'shape': key, 'repeat': n}], 'loop': i}"""
    if len(d) < 2:
        raise AnimError("short action")
    n, loop = d[0], d[1]
    if len(d) < 2 + 50 * n:
        raise AnimError("action shorter than its items")
    items = []
    for i in range(n):
        o = 2 + 50 * i
        tl = list(struct.unpack_from("<8I", d, o))
        freq, trans, shape = struct.unpack_from("<fII", d, o + 32)
        rep, blend, freq8, custom, design = struct.unpack_from("<BBBBH", d, o + 44)
        items.append({"tracklists": tl, "freq": freq, "shape": shape, "repeat": rep, "blend": blend})
    return {"items": items, "loop": loop}


def _key(d, o, end, ktype, structsize, first):
    """Parse one interpolation key body starting at o; returns (rot, pos)."""
    rot = pos = None
    start = o
    if ktype & 3 == 0:
        if ktype & K_ROTQ:
            x, y, z, w = struct.unpack_from("<4h", d, o)
            rot = (x / 32767.0, y / 32767.0, z / 32767.0, w / 32767.0)
            o += 8
        elif ktype & K_ROTMAT:
            rot = ("m",) + struct.unpack_from("<9f", d, o)
            o += 36
    else:
        nv = ktype & 3
        vs = [struct.unpack_from("<3f", d, o + 12 * q) for q in range(nv)]
        o += 12 * nv
        pos = vs[0]  # Ray1Map order: Vector2, Vector1, Vector0 -> value is read last? keep first, see check
        pos = vs[-1] if nv > 1 else vs[0]
    return rot, pos, o


def parse_tracklist(d):
    if len(d) < 4:
        raise AnimError("short track list")
    ntr, lflags = struct.unpack_from("<HH", d, 0)
    o = 4
    tracks = []
    for t in range(ntr):
        if o + 8 > len(d):
            raise AnimError(f"track {t} header past end")
        flags, gizmo, dlen = struct.unpack_from("<HHI", d, o)
        o += 8
        typ = obj = None
        if flags & T_ANIMS:
            if flags & 0x3F00 == 0:
                typ = struct.unpack_from("<i", d, o)[0]
                o += 4
        else:
            obj = struct.unpack_from("<I", d, o)[0]
            o += 4
        nev = struct.unpack_from("<I", d, o)[0]
        o += 4
        end = len(d)
        if nev > 100000:
            raise AnimError(f"track {t}: bad event count")
        events, ok = [], True
        p = o
        ev0 = None
        try:
            for i in range(nev):
                if flags & T_UNDER256:
                    frames = d[p]
                    p += 1
                else:
                    frames = struct.unpack_from("<H", d, p)[0]
                    p += 2
                if i == 0 or not flags & T_SAMEFLAGS:
                    f = struct.unpack_from("<H", d, p)[0]
                    p += 2
                    basic, etype = f & 63, (f >> 6) & 31
                else:
                    basic, etype = ev0["basic"], ev0["etype"]
                ev = {"frames": frames & 0x7FFF, "basic": basic, "etype": etype, "rot": None, "pos": None}
                if etype == 2:
                    if basic & 0x20:  # symmetric: u32 only
                        p += 4
                    else:
                        if i == 0 or not flags & T_SAMESIZE:
                            ssize = struct.unpack_from("<H", d, p)[0]
                            p += 2
                        else:
                            ssize = ev0["ssize"]
                        if i == 0 or not flags & T_SAMETYPE:
                            ktype = struct.unpack_from("<H", d, p)[0]
                            p += 2
                        else:
                            ktype = ev0["ktype"]
                        kstart = p
                        ev["rot"], ev["pos"], p = _key(d, p, end, ktype, ssize, i == 0)
                        if ktype & K_TIME:  # optional time block inside the declared struct size
                            body = ssize - (4 if i == 0 or not flags & T_SAMESIZE else 0)
                            used = p - kstart
                            if used + 4 <= ssize - 4 and p + 4 <= end:
                                n = struct.unpack_from("<I", d, p)[0]
                                p += 4 + 4 * max(2 * n - 1, 0)
                        ev["ssize"], ev["ktype"] = ssize, ktype
                elif etype == 1:  # AI function: u32 n, n x (i32 parameter, u16 node type, u8 flags, u8 category)
                    n = struct.unpack_from("<I", d, p)[0]
                    ev["ai"] = [struct.unpack_from("<iHBB", d, p + 4 + 8 * q) for q in range(n)]
                    p += 4 + 8 * n
                elif etype == 4:  # morph key: i32 bone, channel, target1, target2, f32 prog, factor
                    p += 24
                elif etype in (0, 8, 16):  # empty, goto label, set time to label: no data
                    pass
                else:
                    ok = False
                    break
                if ev0 is None:
                    ev0 = ev
                events.append(ev)
        except struct.error:
            ok = False
        tracks.append({"flags": flags, "gizmo": gizmo, "type": typ, "obj": obj, "events": events,
                       "ok": ok, "ktype": ev0.get("ktype") if ev0 else None, "dlen": dlen})
        if not ok:
            raise AnimError(f"track {t}: unsupported event")
        o = p
    if o != len(d):
        raise AnimError(f"{len(d) - o} bytes left after {ntr} tracks")
    return tracks


def main():
    sys.path.insert(0, __file__.rsplit("/", 1)[0])
    from jade import Index
    ix = Index(sys.argv[1])
    tr = parse_tracklist(ix.get(int(sys.argv[2], 16)))
    print(f"{len(tr)} tracks, ok {sum(t['ok'] for t in tr)}")
    for i, t in enumerate(tr[:8]):
        e = t["events"]
        print(f" {i:2d} flags={t['flags']:04x} gizmo={t['gizmo']:5d} ktype={t['ktype']} events={len(e)} "
              f"frames={sum(x['frames'] for x in e)} first rot={e[0]['rot'] if e else None} pos={e[0]['pos'] if e else None}")


if __name__ == "__main__":
    main()


def find_kit(ix, owner_records):
    """Action kit key referenced by one of the owner .gao records: a u32 list whose non-zero entries
    are mostly parseable actions. Returns the key with the most actions, or None."""
    best, best_n = None, 0
    for d in owner_records:
        for j in range(0, len(d) - 3):
            v = struct.unpack_from("<I", d, j)[0]
            if v < 0x01000000 or v not in ix.loc:
                continue
            r = ix.get(v)
            if len(r) < 8 or len(r) % 4:
                continue
            keys = [k for k in struct.unpack_from(f"<{len(r) // 4}I", r) if k]
            if len(keys) < 2 or not all(k in ix.loc for k in keys[:8]):
                continue
            n = 0
            for k in keys[:16]:
                if k not in ix.loc:
                    continue
                try:
                    act = parse_action(ix.get(k))
                    if act["items"] and act["items"][0]["tracklists"][0] in ix.loc:
                        n += 1
                except (AnimError, struct.error):
                    pass
            if n >= max(2, len(keys[:16]) // 2) and len(keys) > best_n:
                best, best_n = v, len(keys)
    return best


def clip(tracks, freq):
    """Tracks -> {gizmo: {'rot': [(t, quat)], 'pos': [(t, xyz)]}}; times in seconds."""
    out = {}
    freq = freq if freq and freq > 0 else 15.0
    for t in tracks:
        ch = out.setdefault(t["gizmo"], {"rot": [], "pos": []})
        time = 0.0
        for ev in t["events"]:
            if ev["rot"] is not None and len(ev["rot"]) == 4:
                q = ev["rot"]
                n = sum(c * c for c in q) ** 0.5 or 1.0
                ch["rot"].append((time / freq, tuple(c / n for c in q)))
            if ev["pos"] is not None:
                ch["pos"].append((time / freq, ev["pos"]))
            time += ev["frames"]
    return out
