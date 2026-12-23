# -*- coding: utf-8 -*-
"""对指定 APK 试算 v2 CHUNKED_SHA256 的几种组合，找出与 apksigner 判定一致的算法。

用法: python v2_variants.py <apk> [目标digest(hex)]
不给目标时只打印各变体结果，供人工比对 apksigner 报的 actual。
"""
import hashlib
import struct
import sys

MAGIC = b"APK Sig Block 42"


def chunked(data):
    chunks = []
    for i in range(0, len(data), 1024 * 1024):
        piece = data[i:i + 1024 * 1024]
        chunks.append(hashlib.sha256(b"\xa5" + struct.pack("<I", len(piece)) + piece).digest())
    return hashlib.sha256(b"\x5a" + struct.pack("<I", len(chunks)) + b"".join(chunks)).digest()


def main():
    path = sys.argv[1]
    target = sys.argv[2].lower() if len(sys.argv) > 2 else ""
    blob = open(path, "rb").read()

    eocd = blob.rfind(b"PK\x05\x06")
    cd_size, cd_offset = struct.unpack("<II", blob[eocd + 12:eocd + 20])
    assert blob[cd_offset - 16:cd_offset] == MAGIC
    size2 = struct.unpack("<Q", blob[cd_offset - 24:cd_offset - 16])[0]
    block_start = cd_offset - 8 - size2
    print("块 start=%d end=%d  真实CD=%d" % (block_start, cd_offset, cd_offset))

    entries = blob[:block_start]
    cd_bytes = blob[cd_offset:cd_offset + cd_size]
    eocd_raw = blob[eocd:]

    def eocd_with_cd(value):
        b = bytearray(eocd_raw)
        struct.pack_into("<I", b, 16, value)
        return bytes(b)

    variants = {
        "A chunk3=EOCD(cd=块起点)": [entries, cd_bytes, eocd_with_cd(block_start)],
        "B chunk3=EOCD(cd=真实CD)": [entries, cd_bytes, eocd_with_cd(cd_offset)],
        "C chunk1 含块": [blob[:cd_offset], cd_bytes, eocd_with_cd(block_start)],
        "D chunk1 含块+chunk3原样": [blob[:cd_offset], cd_bytes, eocd_with_cd(cd_offset)],
        "E 只有1+2": [entries, cd_bytes],
        "F chunk3用完整EOCD但cd=0": [entries, cd_bytes, eocd_with_cd(0)],
    }
    for name, parts in variants.items():
        got = hashlib.sha256(b"".join(chunked(p) for p in parts)).digest()
        mark = ""
        if target:
            mark = "  ★ 命中" if got.hex() == target else ""
        print("%-28s %s%s" % (name, got.hex(), mark))

    # apksig 是把三段拼成一个连续流再按 1MB 切块（不是每段各自分块再合并）
    print("\n[连续流分块]")
    streams = {
        "G 拼接(cd=块起点)": entries + cd_bytes + eocd_with_cd(block_start),
        "H 拼接(cd=真实CD)": entries + cd_bytes + eocd_with_cd(cd_offset),
    }
    for name, s in streams.items():
        got = chunked(s)
        mark = "  ★ 命中" if target and got.hex() == target else ""
        print("%-28s %s%s" % (name, got.hex(), mark))

    # 各段独立分块，但共用一个 0x5a 收尾（apksig 的真实做法）
    def chunk_digests(data):
        out = []
        for i in range(0, len(data), 1024 * 1024):
            piece = data[i:i + 1024 * 1024]
            out.append(hashlib.sha256(b"\xa5" + struct.pack("<I", len(piece)) + piece).digest())
        return out

    def final(all_digests):
        return hashlib.sha256(
            b"\x5a" + struct.pack("<I", len(all_digests)) + b"".join(all_digests)).digest()

    print("\n[独立分块 + 统一收尾]")
    for name, eo in (("I 各段分块(cd=块起点)", eocd_with_cd(block_start)),
                     ("J 各段分块(cd=真实CD)", eocd_with_cd(cd_offset))):
        got = final(chunk_digests(entries) + chunk_digests(cd_bytes) + chunk_digests(eo))
        mark = "  ★ 命中" if target and got.hex() == target else ""
        print("%-28s %s%s" % (name, got.hex(), mark))


if __name__ == "__main__":
    main()
