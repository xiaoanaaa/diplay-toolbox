# -*- coding: utf-8 -*-
"""核验 ad-hoc 签名 ipa：签名目录、架构、版本、五平台字符串、内置清单。"""
import json
import plistlib
import struct
import zipfile

import sys
IPA = sys.argv[1] if len(sys.argv) > 1 else r"H:/工具箱(1)/输出/DiPlay-1.5.3-adhoc.ipa"

z = zipfile.ZipFile(IPA)
names = z.namelist()
print("ipa 条目:", len(names))
print("Payload 顶层:", sorted({n.split("/")[1] for n in names if n.startswith("Payload/")})[:5])

CRIT = "Payload/DiPlay.app/_CodeSignature/CodeResources"
sf = "Payload/DiPlay.app/_CodeSignature/CodeResources"
print("\n[1] 签名文件")
for p in ["Payload/DiPlay.app/_CodeSignature/CodeResources", "Payload/DiPlay.app/Info.plist"]:
    print("   ", ("有" if p in names else "缺"), p, (z.getinfo(p).file_size if p in names else ""), "bytes")
print("   _CodeSignature 下文件数:", sum(1 for n in names if "_CodeSignature/" in n))

print("\n[2] 主二进制架构")
binname = "Payload/DiPlay.app/DiPlay"
if binname in names:
    head = z.read(binname)[:16]
    magic = struct.unpack("<I", head[:4])[0]
    cpu, sub = struct.unpack("<ii", head[4:12])
    print("    magic=0x%08x CPU=0x%08x SUB=0x%08x -> %s / %s" % (
        magic, cpu & 0xFFFFFFFF, sub & 0xFFFFFFFF,
        {0x0100000C: "arm64", 0x01000007: "x86_64", 0x0C: "arm"}.get(cpu & 0xFFFFFFFF, "?"),
        {0: "ALL", 2: "V8"}.get(sub & 0xFFFFFFFF, sub)))
    print("    大小: %.1f KB" % (z.getinfo(binname).file_size / 1024))

print("\n[3] Info.plist")
with z.open("Payload/DiPlay.app/Info.plist") as f:
    info = plistlib.load(f)
for k in ["CFBundleIdentifier", "CFBundleShortVersionString", "CFBundleVersion",
          "MinimumOSVersion", "CFBundleExecutable", "CFBundleDisplayName"]:
    print("   %-28s %s" % (k, info.get(k)))

print("\n[4] 五平台序列号是否编进二进制")
blob = z.read(binname) if binname in names else b""
for p in ["wt/ddb66eefd98476f3", "fy/d42599c0446bdafc", "cs75p/91ee0710f45b5e2e",
          "unit/adf2a6e17d73b1e4", "55p/9eb35d3cdd129f1c"]:
    _, serial = p.split("/")
    print("   %-6s %-18s %s" % (p.split("/")[0], serial, "命中" if serial.encode() in blob else "缺失"))

print("\n[5] 内置兜底清单")
mp = "Payload/DiPlay.app/cloud_manifest.json"
if mp in names:
    m = json.loads(z.read(mp).decode("utf-8"))
    files = m.get("files", {})
    pref = {}
    for k in files:
        pref[k.split("-")[0]] = pref.get(k.split("-")[0], 0) + 1
    print("   条目:", len(files), "前缀:", dict(sorted(pref.items())), "generated_at:", m.get("generated_at"))
else:
    print("   缺失")

print("\n[6] 有无 Frameworks / PlugIns（ad-hoc 需由内向外签）")
print("   Frameworks:", any("/Frameworks/" in n for n in names))
print("   PlugIns   :", any("/PlugIns/" in n for n in names))
