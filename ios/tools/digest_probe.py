# -*- coding: utf-8 -*-
"""在参考包的签名块里搜各种摘要变体，判断哪种 chunk 组合是 apksig 真正用的。

用法: python digest_probe.py <已签名的 apk>
"""
import hashlib
import struct
import sys

MAGIC = b"APK Sig Block 42"


def chunked(data, chunk_size=1024 * 1024):
    chunks = []
    for i in range(0, len(data), chunk_size):
        piece = data[i:i + chunk_size]
        chunks.append(hashlib.sha256(b"\xa5" + struct.pack("<I", len(piece)) + piece).digest())
    return hashlib.sha256(b"\x5a" + struct.pack("<I", len(chunks)) + b"".join(chunks)).digest()


def main():
    path = sys.argv[1]
    blob = open(path, "rb").read()
    eocd = blob.rfind(b"PK\x05\x06")
    cd_size, cd_offset = struct.unpack("<II", blob[eocd + 12:eocd + 20])
    assert blob[cd_offset - 16:cd_offset] == MAGIC
    size2 = struct.unpack("<Q", blob[cd_offset - 24:cd_offset - 16])[0]
    block_start = cd_offset - 8 - size2
    block = blob[block_start:cd_offset]
    print("块 [%d,%d) 长度 %d" % (block_start, cd_offset, len(block)))

    entries = blob[:block_start]
    cd_bytes = blob[cd_offset:cd_offset + cd_size]
    eocd_raw = blob[eocd:]

    def eocd_cd(v):
        b = bytearray(eocd_raw)
        struct.pack_into("<I", b, 16, v)
        return bytes(b)

    cands = {}
    for tag, parts in {
        "A": [entries, cd_bytes, eocd_cd(block_start)],
        "B": [entries, cd_bytes, eocd_cd(cd_offset)],
        "C": [blob[:cd_offset], cd_bytes, eocd_cd(block_start)],
        "D": [blob[:cd_offset], cd_bytes, eocd_cd(cd_offset)],
        "E": [entries, cd_bytes],
        "F": [entries, cd_bytes, eocd_raw],
    }.items():
        cands[tag] = hashlib.sha256(b"".join(chunked(p) for p in parts)).digest()

    for tag, dg in cands.items():
        hit = block.find(dg)
        print("  %s %s  block内偏移=%s" % (tag, dg.hex(), hit if hit >= 0 else "未命中"))

    # 块内所有 32 字节对齐窗口，看有没有像摘要的（不依赖我的算法）
    print("\n块内所有 32 字节片段（前 12 个，看是否与上面任何一个相同）:")
    seen = 0
    for i in range(0, len(block) - 32):
        seg = block[i:i + 32]
        if seg in cands.values():
            print("  命中 @%d -> %s" % (i, [k for k, v in cands.items() if v == seg]))
            seen += 1
            if seen > 5:
                break


if __name__ == "__main__":
    main()
