"""Pure-Python LZO1X decompressor and the Jade chunk container.

Jade Bin files are a sequence of chunks:
    u32 uncompressed_size, u32 compressed_size, compressed_size bytes
If both sizes are equal, the chunk is stored raw. Otherwise it is LZO1X data.
"""
import struct


class LzoError(ValueError):
    pass


def lzo1x_decompress(src, out_len):
    """Decompress one LZO1X block. Follows the reference lzo1x_decompress_safe state machine."""
    dst = bytearray()
    ip = 0
    n = len(src)

    def byte():
        nonlocal ip
        if ip >= n:
            raise LzoError("input overrun")
        b = src[ip]
        ip += 1
        return b

    def copy_lit(cnt):
        nonlocal ip
        if ip + cnt > n:
            raise LzoError("input overrun in literal")
        dst.extend(src[ip:ip + cnt])
        ip += cnt

    def copy_match(dist, cnt):
        start = len(dst) - dist
        if start < 0:
            raise LzoError("lookbehind overrun")
        if dist >= cnt:
            dst.extend(dst[start:start + cnt])
        else:
            for i in range(cnt):
                dst.append(dst[start + i])

    def ext_len(t, base):
        # length continues with zero bytes (+255 each), then a final byte
        while t == 0:
            b = byte()
            if b == 0:
                base += 255
                continue
            return base + b
        return t

    state = 0  # number of trailing literals after last match (0, 1-3, or 4 = long run)
    t = byte()
    if t > 17:
        copy_lit(t - 17)
        state = 4 if t - 17 >= 4 else t - 17
        t = byte()
    else:
        ip -= 1
        t = byte()

    while True:
        if t >= 64:  # M2
            cnt = (t >> 5) - 1 + 2
            dist = ((t >> 2) & 7) + (byte() << 3) + 1
            copy_match(dist, cnt)
        elif t >= 32:  # M3
            cnt = t & 31
            if cnt == 0:
                cnt = ext_len(0, 31)
            cnt += 2
            lo = byte(); hi = byte()
            dist = ((lo | (hi << 8)) >> 2) + 1
            t = lo
            copy_match(dist, cnt)
        elif t >= 16:  # M4
            cnt = t & 7
            if cnt == 0:
                cnt = ext_len(0, 7)
            cnt += 2
            lo = byte(); hi = byte()
            dist = ((t & 8) << 11) + ((lo | (hi << 8)) >> 2)
            if dist == 0:
                break  # end of stream
            dist += 0x4000
            t = lo
            copy_match(dist, cnt)
        else:  # t < 16
            if state == 0:  # literal run
                cnt = t
                if cnt == 0:
                    cnt = ext_len(0, 15)
                copy_lit(cnt + 3)
                state = 4
                t = byte()
                continue
            elif state < 4:  # M1 short match, 2 bytes, after 1-3 literals
                dist = (t >> 2) + (byte() << 2) + 1
                copy_match(dist, 2)
            else:  # M1 3-byte match after a long literal run
                dist = (t >> 2) + (byte() << 2) + 2049
                copy_match(dist, 3)
            # M1: trailing-literal bits come from the first instruction byte (t itself)
        # trailing literals encoded in low 2 bits of last instruction byte
        state = t & 3
        if state:
            copy_lit(state)
        t = byte()

    if len(dst) != out_len:
        raise LzoError(f"output length {len(dst)} != expected {out_len}")
    if ip != n:
        raise LzoError(f"{n - ip} trailing input bytes")
    return bytes(dst)


def jade_unpack(data):
    """Unpack a Jade chunked file. Returns bytes, or raises LzoError if data is not chunked."""
    out = bytearray()
    p = 0
    n = len(data)
    while p < n:
        if p + 8 > n:
            if any(data[p:]):
                raise LzoError(f"truncated chunk header at {p}")
            break
        usize, csize = struct.unpack_from("<II", data, p)
        if usize == 0 and csize == 0:  # sector padding (files are 2048-byte aligned)
            if any(data[p:]):
                raise LzoError(f"non-zero data after padding marker at {p}")
            break
        p += 8
        if csize == 0 or usize == 0 or p + csize > n or usize > 64 * 1024 * 1024:
            raise LzoError(f"bad chunk at {p - 8}: usize={usize} csize={csize}")
        block = data[p:p + csize]
        p += csize
        out += block if usize == csize else lzo1x_decompress(block, usize)
    return bytes(out)
