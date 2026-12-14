#!/usr/bin/env python3
"""Ubisoft "Dare" sound banks of PoP: The Sands of Time (PC) -> WAV. Stdlib only.

Containers (game/Sound):
  NAME.fat  index, entries: u32 self_pos, u32 offset, u32 size, u32 0, u32 name_len, name[name_len]
  NAME.big  data referenced by the index (banks .sb0, streams .ss0/.ls0, project .sp0)

Bank .sb0, version 0x000A0004 (layout as in vgmstream ubi_sb.c, "PoP SoT PC" config):
  0x00 version, 0x04 section1_num, 0x08 section2_num, 0x0c section3_num, 0x10 sectionX_size
  0x1c section1  (0x64-byte entries: events / sequences)
       section2  (0x80-byte resource headers; type 1 = audio)
       sectionX  (sectionX_size bytes)
       section3  (section3_num x (u32 subblock_id, u32 size))
       sound data (subblocks in section3 order)
  Audio header: 0x00 id, 0x04 type=1, 0x08 stream size, 0x10 stream offset, 0x24 streamed flag,
                0x28 loop flag, 0x2c software flag, 0x30 num_samples, 0x44 sample rate, 0x4a channels (u8),
                0x4c stream type (1 PCM, 2 Ubi ADPCM, 3 Ubi IMA), 0x50 external file name
  Internal sounds: offset is relative to a subblock: 0 = hardware (raw PCM), 1 = software (codec).

Ubi IMA v5 stream: u32 version=5, ...; 0x0e u16 header_samples (10); per channel at 0x10+4*ch:
  s16 history, s8 step index; PCM starts at 0x1c: header_samples x channels x s16, then
  IMA nibbles. Mono: high nibble first. Stereo: one byte per frame, high = left, low = right.
  Delta = ((2*mag + 1) * step) >> 3.

Usage: sound.py survey BANK_DIR
       sound.py extract BANK_DIR OUT_DIR [-j N]
"""
import argparse
import collections
import json
import os
import struct
import sys
import wave
from concurrent.futures import ProcessPoolExecutor

IMA_STEP = [7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60,
            66, 73, 80, 88, 97, 107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371,
            408, 449, 494, 544, 598, 658, 724, 796, 876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878,
            2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871, 5358, 5894, 6484, 7132, 7845,
            8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623, 27086,
            29794, 32767]
IMA_INDEX = [-1, -1, -1, -1, 2, 4, 6, 8]
# (step_index, code) -> (delta, next_index)
_TAB = []
for _si in range(89):
    for _c in range(16):
        _d = ((2 * (_c & 7) + 1) * IMA_STEP[_si]) >> 3
        _TAB.append((-_d if _c & 8 else _d, min(88, max(0, _si + IMA_INDEX[_c & 7])) * 16))

CODECS = {1: "pcm", 2: "ubi_adpcm", 3: "ubi_ima"}


def read_fat(path):
    fat = open(path, "rb").read()
    p, out = 0, []
    while p + 20 <= len(fat):
        _, off, size, _, nl = struct.unpack_from("<5I", fat, p)
        out.append((fat[p + 20:p + 20 + nl].split(b"\0")[0].decode(), off, size))
        p += 20 + nl
    return out


def parse_bank(d):
    ver, n1, n2, n3, nx = struct.unpack_from("<5I", d, 0)
    if ver not in (0x000A0002, 0x000A0004):
        raise ValueError(f"bank version {ver:#x}")
    s2 = 0x1c + n1 * 0x64
    s3 = s2 + n2 * 0x80 + nx
    sub = [struct.unpack_from("<II", d, s3 + i * 8) for i in range(n3)]
    data = s3 + n3 * 8
    sounds = []
    for i in range(n2):
        e = s2 + i * 0x80
        rid, rtype = struct.unpack_from("<II", d, e)
        if rtype != 1:
            continue
        size, off = struct.unpack_from("<I4xI", d, e + 0x08)
        streamed, loop = struct.unpack_from("<II", d, e + 0x24)
        nsamp = struct.unpack_from("<I", d, e + 0x30)[0]
        rate = struct.unpack_from("<H", d, e + 0x44)[0]
        ch = d[e + 0x4a]
        stype = struct.unpack_from("<I", d, e + 0x4c)[0]
        software = struct.unpack_from("<I", d, e + 0x2c)[0] & 1
        if not streamed & 1 and not software:
            stype = 1  # hardware sound: raw PCM on PC, stream type field is garbage
        name = d[e + 0x50:e + 0x80].split(b"\0")[0].decode("latin-1")
        s = {"id": rid, "size": size, "offset": off, "streamed": bool(streamed & 1), "loop": bool(loop & 1),
             "samples": nsamp, "rate": rate, "channels": ch, "codec": CODECS.get(stype, f"type{stype}")}
        if s["streamed"]:
            s["file"] = name.lower()
        else:
            want = 1 if software else 0
            base = data
            for sid, ssize in sub:
                if sid == want:
                    break
                base += ssize
            s["offset"] = base + off
        sounds.append(s)
    return sounds


def decode_ubi_ima(b, channels):
    """b: whole stream (bytes). Returns interleaved s16 samples as array('h')."""
    from array import array
    if struct.unpack_from("<I", b, 0)[0] != 5:
        raise ValueError("Ubi IMA version != 5")
    hs = struct.unpack_from("<H", b, 0x0e)[0]
    hist = [struct.unpack_from("<h", b, 0x10 + 4 * c)[0] for c in range(channels)]
    idx = [min(88, max(0, struct.unpack_from("<b", b, 0x12 + 4 * c)[0])) * 16 for c in range(channels)]
    o = 0x1c
    out = array("h", b[o:o + hs * channels * 2])
    o += hs * channels * 2
    tab = _TAB
    res = []
    app = res.append
    if channels == 1:
        h, i = hist[0], idx[0]
        for byte in b[o:]:
            d, i2 = tab[i + (byte >> 4)]
            h += d
            h = 32767 if h > 32767 else -32768 if h < -32768 else h
            app(h)
            d, i = tab[i2 + (byte & 15)]
            h += d
            h = 32767 if h > 32767 else -32768 if h < -32768 else h
            app(h)
            i = i
    else:
        hl, il = hist[0], idx[0]
        hr, ir = hist[1], idx[1]
        for byte in b[o:]:
            d, il = tab[il + (byte >> 4)]
            hl += d
            hl = 32767 if hl > 32767 else -32768 if hl < -32768 else hl
            d, ir = tab[ir + (byte & 15)]
            hr += d
            hr = 32767 if hr > 32767 else -32768 if hr < -32768 else hr
            app(hl)
            app(hr)
    out.extend(res)
    return out


def write_wav(path, pcm, rate, channels):
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        if sys.byteorder != "little":
            pcm.byteswap()
        w.writeframes(pcm.tobytes())


def _job(args):
    src, off, size, s, out = args
    with open(src, "rb") as f:
        f.seek(off)
        b = f.read(size)
    if s["codec"] == "ubi_ima":
        pcm = decode_ubi_ima(b, s["channels"])
    elif s["codec"] == "pcm":
        from array import array
        pcm = array("h", b[:len(b) // 2 * 2])
    else:
        return out, "skipped " + s["codec"]
    if s["samples"] and len(pcm) > s["samples"] * s["channels"]:
        del pcm[s["samples"] * s["channels"]:]
    write_wav(out, pcm, s["rate"], s["channels"])
    return out, "ok"


def collect(bank_dir):
    """Yields (bank_relpath, sound) for every audio resource in every bank."""
    for root, _, files in os.walk(bank_dir):
        for fn in sorted(files):
            if not fn.endswith(".sb0"):
                continue
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, bank_dir)
            try:
                for s in parse_bank(open(p, "rb").read()):
                    yield rel, s
            except (ValueError, struct.error) as e:
                print(f"{rel}: {e}", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["survey", "extract"])
    ap.add_argument("banks")
    ap.add_argument("out", nargs="?")
    ap.add_argument("-j", type=int, default=os.cpu_count())
    a = ap.parse_args()

    allsnd = list(collect(a.banks))
    if a.cmd == "survey":
        c = collections.Counter((s["codec"], s["streamed"], s["channels"], s["rate"], s.get("file", "-"))
                                for _, s in allsnd)
        for k, v in c.most_common():
            print(v, k)
        uniq = {(s.get("file"), s["offset"]) if s["streamed"] else (r, s["offset"]) for r, s in allsnd}
        print(len(allsnd), "audio headers,", len(uniq), "unique sounds")
        return

    jobs, manifest, seen = [], [], {}
    for rel, s in allsnd:
        bank = rel[:-4]
        if s["streamed"]:
            src = os.path.join(os.path.dirname(os.path.join(a.banks, rel)), s["file"])
            if not os.path.exists(src):
                src = os.path.join(a.banks, s["file"])
            key = (src, s["offset"])
            sub = "streams/" + s["file"].replace(".", "_")
            name = f"{s['offset']:08x}.wav"
        else:
            src = os.path.join(a.banks, rel)
            key = (src, s["offset"])
            sub = bank
            name = f"{s['id']:08x}.wav"
        if key in seen:
            manifest.append({"bank": bank, **s, "wav": seen[key]})
            continue
        os.makedirs(os.path.join(a.out, sub), exist_ok=True)
        rel_out = f"{sub}/{name}"
        seen[key] = rel_out
        manifest.append({"bank": bank, **s, "wav": rel_out})
        jobs.append((src, s["offset"], s["size"], s, os.path.join(a.out, rel_out)))
    jobs.sort(key=lambda j: -j[2])  # big streams first for better packing
    stat = collections.Counter()
    with ProcessPoolExecutor(a.j) as ex:
        for n, (out, st) in enumerate(ex.map(_job, jobs, chunksize=1), 1):
            stat[st] += 1
            if n % 200 == 0:
                print(f"{n}/{len(jobs)}", flush=True)
    with open(os.path.join(a.out, "_sounds.json"), "w") as f:
        json.dump(manifest, f, indent=0)
    print(dict(stat), f"-> {a.out}")


if __name__ == "__main__":
    main()
