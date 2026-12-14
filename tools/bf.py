#!/usr/bin/env python3
"""Extractor for Jade engine BIG archives (.bf) — Prince of Persia: The Sands of Time (2003).

Format (little-endian), as observed in prince.bf (version 0x25):

  Header (0x00):
    char[4] magic        "BIG\\0"
    u32     version      0x25
    u32     num_files
    u32     num_dirs
    u32[2]  zero
    i32[2]  -1
    u32     max_files    capacity of every table below
    u32     num_fats     (1)
    u32     init_key
  FAT header (0x2C):
    u32     num_files
    u32     num_dirs
    u32     table_offset (0x44)
    i32     next_fat     -1 = none
    u32     zero
    u32     max_files - 1
  Offset table  (table_offset), max_files x {u32 data_offset, u32 key}. Offset 0 = empty slot.
  File table    (after offset table), max_files x 84 bytes:
                  u32 size, i32 next, i32 prev, i32 dir, u32 unix_time, char[64] name
  Dir table     (after file table), max_files x 84 bytes:
                  i32 first_file, i32 first_subdir, i32 next, i32 prev, i32 parent, char[64] name
  Data          at data_offset: u32 size, then size bytes.

The key is the file ID the engine uses for cross-references between Bin files.

Usage:
  bf.py info    ARCHIVE
  bf.py list    ARCHIVE [--json]
  bf.py extract ARCHIVE OUTDIR [--filter SUBSTR] [--raw]

By default extract also unpacks LZO-chunked Bin files (see lzo.py); files that are
not chunked are written as stored. --raw writes every entry exactly as stored.
"""
import argparse
import datetime
import json
import os
import signal
import struct
import sys

from lzo import LzoError, jade_unpack

signal.signal(signal.SIGPIPE, signal.SIG_DFL)  # quiet exit when piped into head

ENTRY = 84
NAME_OFF = 20


class BigArchive:
    def __init__(self, path):
        self.path = path
        self.f = open(path, "rb")
        self.size = os.fstat(self.f.fileno()).st_size
        self._read_header()
        self._read_tables()

    def _read(self, off, n):
        self.f.seek(off)
        b = self.f.read(n)
        if len(b) != n:
            raise ValueError(f"short read at 0x{off:x}: want {n}, got {len(b)}")
        return b

    def _read_header(self):
        h = self._read(0, 0x44)
        if h[:4] != b"BIG\0":
            raise ValueError(f"not a BIG archive: magic {h[:4]!r}")
        (self.version, self.num_files, self.num_dirs) = struct.unpack_from("<3I", h, 4)
        self.max_files, self.num_fats, self.init_key = struct.unpack_from("<3I", h, 0x20)
        fat_files, fat_dirs, self.table_off, self.next_fat = struct.unpack_from("<3Ii", h, 0x2C)
        if self.num_fats != 1 or self.next_fat != -1:
            raise NotImplementedError(f"multiple FATs not supported (num_fats={self.num_fats})")
        if (fat_files, fat_dirs) != (self.num_files, self.num_dirs):
            raise ValueError("FAT counts differ from header counts")

    @staticmethod
    def _name(b, base):
        return b[base + NAME_OFF:base + ENTRY].split(b"\0", 1)[0].decode("latin-1")

    def _read_tables(self):
        m = self.max_files
        offs = self._read(self.table_off, m * 8)
        file_tab_off = self.table_off + m * 8
        dir_tab_off = file_tab_off + m * ENTRY
        files = self._read(file_tab_off, m * ENTRY)

        self.dirs = []
        dirs = self._read(dir_tab_off, self.num_dirs * ENTRY)
        for i in range(self.num_dirs):
            first_file, first_sub, nxt, prv, parent = struct.unpack_from("<5i", dirs, i * ENTRY)
            self.dirs.append({"name": self._name(dirs, i * ENTRY), "parent": parent})

        self.entries = []
        for i in range(m):
            off, key = struct.unpack_from("<II", offs, i * 8)
            if off == 0:
                continue
            size, nxt, prv, d, ts = struct.unpack_from("<I3iI", files, i * ENTRY)
            self.entries.append({
                "index": i,
                "key": key,
                "offset": off,
                "size": size,
                "dir": d,
                "path": self.dir_path(d),
                "name": self._name(files, i * ENTRY),
                "time": ts,
            })
        if len(self.entries) != self.num_files:
            raise ValueError(f"found {len(self.entries)} entries, header says {self.num_files}")

    def dir_path(self, d):
        parts = []
        seen = set()
        while 0 <= d < len(self.dirs) and d not in seen:
            seen.add(d)
            parts.append(self.dirs[d]["name"])
            d = self.dirs[d]["parent"]
        return "/".join(reversed(parts))

    def read_entry(self, e):
        if e["offset"] + 4 + e["size"] > self.size:
            raise ValueError(f"entry {e['index']} runs past end of file")
        (stored,) = struct.unpack("<I", self._read(e["offset"], 4))
        if stored != e["size"]:
            raise ValueError(f"entry {e['index']} size mismatch: table {e['size']}, data {stored}")
        return self._read(e["offset"] + 4, e["size"])


def safe_component(s):
    s = s.replace("\\", "_").replace("/", "_").replace("\0", "")
    return s if s not in ("", ".", "..") else "_"


def cmd_info(a):
    ar = BigArchive(a.archive)
    print(f"archive   {a.archive}")
    print(f"version   0x{ar.version:x}")
    print(f"files     {ar.num_files}")
    print(f"dirs      {ar.num_dirs}: " + ", ".join(ar.dir_path(i) for i in range(ar.num_dirs)))
    print(f"capacity  {ar.max_files}")
    total = sum(e["size"] for e in ar.entries)
    print(f"data      {total / 1048576:.1f} MiB in entries, archive {ar.size / 1048576:.1f} MiB")
    by_dir = {}
    for e in ar.entries:
        by_dir.setdefault(e["path"], [0, 0])
        by_dir[e["path"]][0] += 1
        by_dir[e["path"]][1] += e["size"]
    for p, (n, s) in sorted(by_dir.items()):
        print(f"  {p:<40} {n:6} files {s / 1048576:9.1f} MiB")
    exts = {}
    for e in ar.entries:
        ext = os.path.splitext(e["name"])[1].lower() or "(none)"
        exts[ext] = exts.get(ext, 0) + 1
    print("extensions " + ", ".join(f"{k}:{v}" for k, v in sorted(exts.items(), key=lambda x: -x[1])))


def cmd_list(a):
    ar = BigArchive(a.archive)
    if a.json:
        json.dump(ar.entries, sys.stdout, indent=1)
        print()
        return
    for e in ar.entries:
        t = datetime.datetime.utcfromtimestamp(e["time"]).strftime("%Y-%m-%d")
        print(f"{e['key']:08x} {e['size']:10} {t} {e['path']}/{e['name']}")


def cmd_extract(a):
    ar = BigArchive(a.archive)
    out = os.path.abspath(a.outdir)
    used = set()
    manifest = []
    n = n_unpacked = 0
    for e in ar.entries:
        full = f"{e['path']}/{e['name']}"
        if a.filter and a.filter.lower() not in full.lower():
            continue
        parts = [safe_component(p) for p in e["path"].split("/")]
        name = safe_component(e["name"])
        rel = os.path.join(*parts, name)
        if rel.lower() in used:  # duplicate names: disambiguate by engine key
            stem, ext = os.path.splitext(name)
            rel = os.path.join(*parts, f"{stem}__{e['key']:08x}{ext}")
        used.add(rel.lower())
        dst = os.path.join(out, rel)
        if not os.path.abspath(dst).startswith(out + os.sep):
            raise ValueError(f"unsafe path {rel!r}")
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        data = ar.read_entry(e)
        packed = False
        if not a.raw:
            try:
                data = jade_unpack(data)
                packed = True
                n_unpacked += 1
            except LzoError:
                pass  # not chunked: keep as stored
        with open(dst, "wb") as fo:
            fo.write(data)
        os.utime(dst, (e["time"], e["time"]))
        manifest.append({**e, "file": rel, "unpacked": packed, "unpacked_size": len(data)})
        n += 1
    with open(os.path.join(out, "_manifest.json"), "w") as fo:
        json.dump(manifest, fo, indent=1)
    print(f"extracted {n} files ({n_unpacked} unpacked from LZO) to {out}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("info"); s.add_argument("archive"); s.set_defaults(fn=cmd_info)
    s = sub.add_parser("list"); s.add_argument("archive"); s.add_argument("--json", action="store_true"); s.set_defaults(fn=cmd_list)
    s = sub.add_parser("extract"); s.add_argument("archive"); s.add_argument("outdir")
    s.add_argument("--filter"); s.add_argument("--raw", action="store_true", help="do not unpack LZO chunks")
    s.set_defaults(fn=cmd_extract)
    a = p.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
