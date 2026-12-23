# -*- coding: utf-8 -*-
"""解析 APK 的 ZIP 尾部结构：EOCD 的 CD 偏移、APK Signing Block 位置。

用法: python inspect_v2.py <apk>
"""
import struct
import sys

MAGIC = b"APK Sig Block 42"


def main():
    path = sys.argv[1]
    blob = open(path, "rb").read()
    print("文件:", path, len(blob), "字节")

    # EOCD 在末尾，可能有注释；从后往前找 PK\x05\x06
    idx = blob.rfind(b"PK\x05\x06")
    if idx < 0:
        raise SystemExit("找不到 EOCD")
    cd_size, cd_offset, comment_len = struct.unpack("<IIH", blob[idx + 12:idx + 22])
    print("EOCD @ %d  cd_size=%d  cd_offset=%d  comment=%d" % (idx, cd_size, cd_offset, comment_len))

    real_cd = blob.find(b"PK\x01\x02")
    print("首个 CD 记录实际位置(搜索 PK\\x01\\x02): %d" % real_cd)

    # 从 CD 位置往前找签名块
    m = blob.rfind(MAGIC, 0, real_cd if real_cd > 0 else len(blob))
    print("magic 位置: %d" % m)
    if m > 0:
        size2 = struct.unpack("<Q", blob[m - 8:m])[0]
        block_start = m - 8 - size2 - 8
        size1 = struct.unpack("<Q", blob[block_start:block_start + 8])[0]
        print("签名块: start=%d size1=%d size2=%d 块总长=%d 结束=%d"
              % (block_start, size1, size2, size2 + 8, m + 16))
        print("EOCD.cd_offset == 块起点 ? %s" % (cd_offset == block_start))
        print("EOCD.cd_offset == 真实CD ? %s" % (cd_offset == real_cd))
        # 列出块内 pair
        pos = block_start + 8
        end = block_start + 8 + size1 - 8 - 16
        while pos < end:
            pair_len = struct.unpack("<Q", blob[pos:pos + 8])[0]
            pid = struct.unpack("<I", blob[pos + 8:pos + 12])[0]
            print("  pair id=0x%08x len=%d" % (pid, pair_len))
            pos += 8 + pair_len


if __name__ == "__main__":
    main()
