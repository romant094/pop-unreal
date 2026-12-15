#!/usr/bin/env python3
"""Assemble sequenced and layered sound resources of PoP: SoT .sb0 banks, the way vgmstream does. Stdlib only.

Section2 resource types (vgmstream ubi_sb.c, PoP SoT PC config):
  1 audio (sound.py), 5/11/12 sequence, 6/13 layer, 8/15 silence, 10 random (not supported by vgmstream).
Sequence header: +0x0c sectionX-relative offset of the chain table, +0x18 loop start, +0x1c loop count,
  +0x28 chain count; chain entries 0x14 bytes, u32 at +0 = section2 index (& 0x3FFFFFFF).
  Output = the chained resources decoded and concatenated (loops are not unrolled).
Layer header: +0x0c sectionX-relative offset of the layer table, +0x20 layer count, +0x30 stream name
  (STREAM.SS0), +0x58 stream offset (+0x60 is not the stream size on PC: use the stream header +0x08). Layer table entries 0x14: +0 sample rate,
  +6 u16 channels, +8 stream type, +0x10 samples.
Layered stream (block version 4): 0x04 layer count, 0x08 stream size, 0x14 block size (fixed), 0x20 + 4*i header size of layer i,
  then the layer headers; blocks: 0x0c + 4*i size of layer i data in this block, then the data per layer.
  Layer i = its header + its data from every block; each layer is a normal Ubi IMA stream.
  Output = one WAV with the layers' channels side by side (like vgmstream's layered layout).

Output: OUT_DIR/<bank>/<id>_seq.wav and <id>_layer.wav, OUT_DIR/_events.json (all sequences, layers, randoms).
Usage: sound_events.py BANK_DIR WAV_DIR OUT_DIR      (WAV_DIR = sound.py output with _sounds.json)
"""
import json
import os
import struct
import sys
import wave
from array import array

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sound import decode_ubi_ima, write_wav  # noqa: E402


def read_wav(path):
    with wave.open(path, "rb") as w:
        return array("h", w.readframes(w.getnframes())), w.getframerate(), w.getnchannels()


def deblock_layers(b, nlayers):
    """Split a version-4 layered stream into per-layer byte strings."""
    ver, n = struct.unpack_from("<II", b, 0)
    if ver != 4 or n != nlayers:
        raise ValueError(f"layer stream version {ver}, layers {n}")
    block = struct.unpack_from("<I", b, 0x14)[0]
    hsz = [struct.unpack_from("<I", b, 0x20 + 4 * i)[0] for i in range(n)]
    p = 0x20 + 4 * n
    out = []
    for i in range(n):
        out.append(bytearray(b[p:p + hsz[i]]))
        p += hsz[i]
    pos = p
    while pos + 0x0c + 4 * n <= len(b):
        sizes = [struct.unpack_from("<I", b, pos + 0x0c + 4 * i)[0] for i in range(n)]
        q = pos + 0x0c + 4 * n
        for i in range(n):
            out[i] += b[q:q + sizes[i]]
            q += sizes[i]
        if block == 0:
            break
        pos += block
    return [bytes(x) for x in out]


def main():
    bank_dir, wav_dir, out_dir = sys.argv[1:4]
    sounds = json.load(open(os.path.join(wav_dir, "_sounds.json")))
    wav_of = {(s["bank"], s["id"]): os.path.join(wav_dir, s["wav"]) for s in sounds if s.get("wav")}
    os.makedirs(out_dir, exist_ok=True)
    events = []
    st = {"sequences": 0, "seq_written": 0, "layers": 0, "layer_written": 0, "randoms": 0, "fail": 0}
    for root, _, files in os.walk(bank_dir):
        for fn in sorted(files):
            if not fn.endswith(".sb0"):
                continue
            bank = os.path.splitext(fn)[0]
            d = open(os.path.join(root, fn), "rb").read()
            ver, n1, n2, n3, nx = struct.unpack_from("<5I", d, 0)
            if ver not in (0xA0002, 0xA0004):
                continue
            s2 = 0x1c + n1 * 0x64
            sx = s2 + n2 * 0x80
            ids = [struct.unpack_from("<I", d, s2 + i * 0x80)[0] for i in range(n2)]
            for i in range(n2):
                e = s2 + i * 0x80
                rid, t = struct.unpack_from("<II", d, e)
                if t in (5, 11, 12):
                    st["sequences"] += 1
                    xo = sx + struct.unpack_from("<I", d, e + 0x0c)[0]
                    cnt = struct.unpack_from("<I", d, e + 0x28)[0]
                    chain = [struct.unpack_from("<I", d, xo + 0x14 * c)[0] & 0x3FFFFFFF for c in range(cnt)]
                    members = [ids[c] if c < n2 else None for c in chain]
                    ev = {"bank": bank, "id": rid, "type": "sequence", "members": members,
                          "loop_start": struct.unpack_from("<I", d, e + 0x18)[0],
                          "loops": struct.unpack_from("<I", d, e + 0x1c)[0]}
                    if cnt > 1:
                        pcm, rate, ch, ok = array("h"), None, None, True
                        for m in members:
                            w = wav_of.get((bank, m))
                            if not w:
                                ok = False
                                break
                            p, r, c = read_wav(w)
                            if rate is None:
                                rate, ch = r, c
                            if (r, c) != (rate, ch):
                                ok = False
                                break
                            pcm += p
                        if ok and pcm:
                            os.makedirs(os.path.join(out_dir, bank), exist_ok=True)
                            ev["wav"] = f"{bank}/{rid:08x}_seq.wav"
                            write_wav(os.path.join(out_dir, ev["wav"]), pcm, rate, ch)
                            st["seq_written"] += 1
                        else:
                            st["fail"] += 1
                            ev["error"] = "member missing or format mismatch"
                    events.append(ev)
                elif t in (6, 13):
                    st["layers"] += 1
                    xo = sx + struct.unpack_from("<I", d, e + 0x0c)[0]
                    nl = struct.unpack_from("<I", d, e + 0x20)[0]
                    name = d[e + 0x30:e + 0x58].split(b"\0")[0].decode("latin-1").lower()
                    soff, ssize = struct.unpack_from("<II", d, e + 0x58)
                    lay = [{"rate": struct.unpack_from("<I", d, xo + 0x14 * j)[0],
                            "channels": struct.unpack_from("<H", d, xo + 0x14 * j + 6)[0],
                            "stream_type": struct.unpack_from("<I", d, xo + 0x14 * j + 8)[0],
                            "samples": struct.unpack_from("<I", d, xo + 0x14 * j + 0x10)[0]} for j in range(nl)]
                    ev = {"bank": bank, "id": rid, "type": "layer", "file": name, "offset": soff, "size": ssize,
                          "layers": lay}
                    try:
                        with open(os.path.join(bank_dir, name), "rb") as f:
                            f.seek(soff)
                            hdr = f.read(0x0c)
                            ssize = struct.unpack_from("<I", hdr, 8)[0]  # +0x60 in the bank is not the size
                            ev["size"] = ssize
                            f.seek(soff)
                            b = f.read(ssize)
                        parts = deblock_layers(b, nl)
                        pcms = [decode_ubi_ima(p, l["channels"]) for p, l in zip(parts, lay)]
                        nfr = min(l["samples"] for l in lay)
                        tot_ch = sum(l["channels"] for l in lay)
                        mix = array("h", bytes(2 * nfr * tot_ch))
                        o = 0
                        for p, l in zip(pcms, lay):
                            c = l["channels"]
                            for k in range(c):
                                mix[o + k::tot_ch] = p[k:nfr * c:c]
                            o += c
                        os.makedirs(os.path.join(out_dir, bank), exist_ok=True)
                        ev["wav"] = f"{bank}/{rid:08x}_layer.wav"
                        write_wav(os.path.join(out_dir, ev["wav"]), mix, lay[0]["rate"], tot_ch)
                        st["layer_written"] += 1
                    except (OSError, ValueError, struct.error) as ex:
                        st["fail"] += 1
                        ev["error"] = str(ex)
                    events.append(ev)
                elif t == 10:
                    st["randoms"] += 1
                    events.append({"bank": bank, "id": rid, "type": "random"})
    with open(os.path.join(out_dir, "_events.json"), "w") as f:
        json.dump(events, f, indent=1)
    print(st)


if __name__ == "__main__":
    main()
