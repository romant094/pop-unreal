"""Reader for unpacked Jade Bin files (output of bf.py extract).

An unpacked Bin file is a chain of resource records:
    u32 size, u32 marker 0xEEFFC099 (bytes 99 C0 FF EE), u32 key, size bytes of data
The key is the engine-wide resource ID. The same key can appear in many Bin files
(shared resources are duplicated per level); the data is expected to be identical.
"""
import glob
import os
import struct

MARKER = 0xEEFFC099


def iter_records(data):
    """Yield (key, data_offset, size). Stops at the first malformed header."""
    p = 0
    n = len(data)
    while p + 12 <= n:
        size, mk, key = struct.unpack_from("<III", data, p)
        if mk != MARKER or p + 12 + size > n:
            return
        yield key, p + 12, size
        p += 12 + size


def parse_file(path):
    with open(path, "rb") as f:
        data = f.read()
    recs = list(iter_records(data))
    end = recs[-1][1] + recs[-1][2] if recs else 0
    return data, recs, end


class Index:
    """key -> (path, offset, size) across all unpacked Bin files; largest record wins."""

    def __init__(self, root):
        self.root = root
        self.loc = {}
        self.files = sorted(glob.glob(os.path.join(root, "**", "*.bin"), recursive=True))
        self._cache = {}
        for path in self.files:
            data, recs, end = parse_file(path)
            if end != len(data):
                continue  # not a record chain (raw file)
            for key, off, size in recs:
                # A key can occur several times (e.g. texture descriptor first, then
                # descriptor + pixels later in the same file): keep the largest record.
                if size and (key not in self.loc or size > self.loc[key][2]):
                    self.loc[key] = (path, off, size)

    def get(self, key):
        loc = self.loc.get(key)
        if not loc:
            return None
        path, off, size = loc
        data = self._cache.get(path)
        if data is None:
            if len(self._cache) > 8:
                self._cache.clear()
            with open(path, "rb") as f:
                data = f.read()
            self._cache[path] = data
        return data[off:off + size]
