# -*- coding: utf-8 -*-
"""穷举 CHUNKED_SHA256 的编码细节，对上 apksig 的标准值。

用法: python brute_digest.py <apk> <entries|cd> <目标hex>
"""
import hashlib
import itertools
import struct
import sys

MAGIC = b"APK Sig Block 42"
CHUNK = 1024 * 1024


def pack(v, big):
    return struct.pack(">I" if big else "<I", v)


def chunked(data, chunk_prefix, big_len, final_prefix, big_count):
    digests = []
    for i in range(0, len(data), CHUNK):
        piece = data[i:i + CHUNK]
        h = hashlib.sha256()
        if chunk_prefix is not None:
            h.update(chunk_prefix)
        h.update(pack(len(piece), big_len))
        h.update(piece)
        digests.append(h.digest())
    h = hashlib.sha256()
    if final_prefix is not None:
        h.update(final_prefix)
    h.update(pack(len(digests), big_count))
    for d in digests:
        h.update(d)
    return h.digest()


def main():
    path, which, target = sys.argv[1], sys.argv[2], sys.argv[3].lower()
    blob = open(path, "rb").read()
    eocd = blob.rfind(b"PK\x05\x06")
    cd_size, cd_offset = struct.unpack("<II", blob[eocd + 12:eocd + 20])
    size2 = struct.unpack("<Q", blob[cd_offset - 24:cd_offset - 16])[0]
    block_start = cd_offset - 8 - size2

    data = blob[:block_start] if which == "entries" else blob[cd_offset:cd_offset + cd_size]
    print("段=%s 长度=%d 分块数=%d" % (which, len(data), (len(data) + CHUNK - 1) // CHUNK))

    for cp, bl, fp, bc in itertools.product(
            [b"\xa5", b"\xa5\x00\x00\x00\x00", None], [False, True],
            [b"\x5a", None], [False, True]):
        got = chunked(data, cp, bl, fp, bc)
        if got.hex() == target:
            print("★ 命中 chunk_prefix=%r big_len=%s final_prefix=%r big_count=%s"
                  % (cp, bl, fp, bc))
            return
    print("没有组合命中")


if __name__ == "__main__":
    main()
