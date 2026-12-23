# -*- coding: utf-8 -*-
"""检查生成包：MANIFEST 是否覆盖 resources.arsc、其存储方式与对齐。"""
import zipfile
import sys

APK = sys.argv[1] if len(sys.argv) > 1 else r"H:/工具箱(1)/工具箱/.tmp_sign/out-v1.apk"

with zipfile.ZipFile(APK) as z:
    names = z.namelist()
    print("条目数:", len(names))
    print("含 resources.arsc:", "resources.arsc" in names)
    for info in z.infolist():
        if info.filename == "resources.arsc":
            print("  arsc compress_type=%d (0=STORED) size=%d comp=%d header_offset=%d"
                  % (info.compress_type, info.file_size, info.compress_size, info.header_offset))
            data_start = info.header_offset + 30 + len(info.filename.encode()) + len(info.extra)
            print("  数据起点=%d  对 4 取余=%d" % (data_start, data_start % 4))
    mf = z.read("META-INF/MANIFEST.MF").decode("utf-8", "replace")
    print("MANIFEST 字节数:", len(mf))
    print("MANIFEST 里含 'Name: resources.arsc':", "Name: resources.arsc" in mf)
    print("MANIFEST 前 300 字:")
    print(mf[:300])
    sf = z.read("META-INF/CERT.SF").decode("utf-8", "replace")
    print("SF 里含 'Name: resources.arsc':", "Name: resources.arsc" in sf)
    print("SF 条目数:", sf.count("\r\nName: ") + sf.count("Name: ") - sf.count("Name: "))
    print("CERT.SF 前 200 字:")
    print(sf[:200])
