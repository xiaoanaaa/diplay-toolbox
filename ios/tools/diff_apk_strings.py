# -*- coding: utf-8 -*-
"""对比两个 APK 的 dex 字符串池，找出安卓版 1.5.3 → 1.5.4 的改动痕迹。

按 DEX 文件格式解析 string_ids / string_data_item（而不是正则扫字节），
拿到的是真正的字符串常量，中文也能读出来。
"""
import struct
import sys
import zipfile


def uleb128(data, pos):
    result = 0
    shift = 0
    while True:
        b = data[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not (b & 0x80):
            return result, pos
        shift += 7


def dex_strings(blob):
    if blob[:4] != b"dex\n":
        return []
    string_ids_size, string_ids_off = struct.unpack_from("<II", blob, 56)
    strings = []
    for i in range(string_ids_size):
        off = struct.unpack_from("<I", blob, string_ids_off + i * 4)[0]
        _size, pos = uleb128(blob, off)
        end = blob.find(b"\x00", pos)
        raw = blob[pos:end]
        try:
            strings.append(raw.decode("utf-8", "replace"))
        except Exception:
            strings.append(raw.decode("latin-1", "replace"))
    return strings


def apk_strings(path):
    z = zipfile.ZipFile(path)
    out = []
    for name in z.namelist():
        if name.startswith("classes") and name.endswith(".dex"):
            out.extend(dex_strings(z.read(name)))
    return out


def interesting(s):
    """过滤掉类名/混淆名一类的噪声，只留人可能看得到的文案与参数"""
    if len(s) < 4:
        return False
    if s.startswith("L") and ("/" in s or ";" in s):
        return False
    if s.startswith("(") or s.startswith("["):
        return False
    if s.count(" ") == 0 and not any("一" <= c <= "鿿" for c in s):
        # 没有空格也没有中文的短标识符，多半是混淆产物
        if len(s) < 8 or not any(c.isalpha() for c in s):
            return False
        if "_" in s and s.count("_") >= 2:
            return False
    return True


def main():
    a_path, b_path = sys.argv[1], sys.argv[2]
    a = set(s for s in apk_strings(a_path) if interesting(s))
    b = set(s for s in apk_strings(b_path) if interesting(s))

    only_a = sorted(a - b)
    only_b = sorted(b - a)

    def show(title, items, limit=120):
        print("========== %s：%d 条 ==========" % (title, len(items)))
        for s in items[:limit]:
            print("  ", s[:170])
        if len(items) > limit:
            print("   ... 还有 %d 条" % (len(items) - limit))
        print()

    show("1.5.3 有、1.5.4 没有", only_a)
    show("1.5.4 新增", only_b)


if __name__ == "__main__":
    main()
