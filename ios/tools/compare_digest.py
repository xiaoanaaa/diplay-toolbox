# -*- coding: utf-8 -*-
"""反推 v2 摘要算法：从参考包里取出期望 digest，再对同一文件试几种 chunk 组合。

用法: python compare_digest.py <参考包>
"""
import hashlib
import struct
import sys

MAGIC = b"APK Sig Block 42"


def read_lp(b, pos):
    n = struct.unpack("<I", b[pos:pos + 4])[0]
    return b[pos + 4:pos + 4 + n], pos + 4 + n


def chunked(data):
    chunks = []
    for i in range(0, len(data), 1024 * 1024):
        piece = data[i:i + 1024 * 1024]
        chunks.append(hashlib.sha256(b"\xa5" + struct.pack("<I", len(piece)) + piece).digest())
    return hashlib.sha256(b"\x5a" + struct.pack("<I", len(chunks)) + b"".join(chunks)).digest()


def main():
    path = sys.argv[1]
    blob = open(path, "rb").read()

    eocd = blob.rfind(b"PK\x05\x06")
    cd_size, cd_offset = struct.unpack("<II", blob[eocd + 12:eocd + 20])
    print("EOCD@%d cd_size=%d cd_offset=%d 文件长=%d" % (eocd, cd_size, cd_offset, len(blob)))

    # 块紧邻 CD 之前
    end = cd_offset
    assert blob[end - 16:end] == MAGIC, "CD 前 16 字节不是 magic"
    size2 = struct.unpack("<Q", blob[end - 24:end - 16])[0]
    block_start = end - 8 - size2
    print("块: start=%d size=%d end=%d" % (block_start, size2, end))

    # 取 v2 pair
    pos = block_start + 8
    expected = None
    while pos < end - 24:
        pair_len = struct.unpack("<Q", blob[pos:pos + 8])[0]
        pid = struct.unpack("<I", blob[pos + 8:pos + 12])[0]
        print("  pair id=0x%08x len=%d pos=%d" % (pid, pair_len, pos))
        if pid == 0x7109871A:
            val, _ = read_lp(blob, pos + 12)
            signers, _ = read_lp(val, 0)
            signer, _ = read_lp(signers, 0)
            signed_data, _ = read_lp(signer, 0)
            digests, p = read_lp(signed_data, 0)
            print("    len(val)=%d signers=%d signer=%d signed_data=%d digests=%d"
                  % (len(val), len(signers), len(signer), len(signed_data), len(digests)))
            while p < len(digests):
                item, p = read_lp(digests, p)
                alg = struct.unpack("<I", item[:4])[0]
                dg, _ = read_lp(item, 4)
                print("    alg=0x%04x digest_len=%d" % (alg, len(dg)))
                if alg == 0x0103:
                    expected = dg
                    print("期望 CHUNKED_SHA256:", dg.hex())
        pos += 8 + pair_len

    if not expected:
        raise SystemExit("没找到 v2 摘要")

    entries = blob[:block_start]
    cd_bytes = blob[cd_offset:cd_offset + cd_size]
    eocd_bytes = blob[eocd:]

    eocd_block_start = bytearray(eocd_bytes)
    struct.pack_into("<I", eocd_block_start, 16, block_start)
    eocd_cd_real = bytearray(eocd_bytes)
    struct.pack_into("<I", eocd_cd_real, 16, cd_offset)

    variants = {
        "A: chunk3=EOCD(cd=块起点)": hashlib.sha256(
            chunked(entries) + chunked(cd_bytes) + chunked(bytes(eocd_block_start))).digest(),
        "B: chunk3=EOCD(原样)": hashlib.sha256(
            chunked(entries) + chunked(cd_bytes) + chunked(bytes(eocd_cd_real))).digest(),
        "C: chunk1 含块": hashlib.sha256(
            chunked(blob[:end]) + chunked(cd_bytes) + chunked(bytes(eocd_block_start))).digest(),
        "D: 不含 chunk3": hashlib.sha256(chunked(entries) + chunked(cd_bytes)).digest(),
    }
    for name, got in variants.items():
        print("%-26s %s  %s" % (name, got.hex(), "★ 命中" if got == expected else ""))


if __name__ == "__main__":
    main()
