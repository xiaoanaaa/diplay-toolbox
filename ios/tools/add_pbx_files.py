# -*- coding: utf-8 -*-
"""把新增的 Swift 文件注册进 Xcode 工程（PBXBuildFile / PBXFileReference / group / Sources）。"""
import re
import sys

PBX = r"H:/工具箱(1)/工具箱/DiPlayIOS/DiPlay.xcodeproj/project.pbxproj"

# (文件名, fileRef UUID, buildFile UUID)
FILES = [
    ("ApkSignDer.swift", "FF00000000000000000000A1", "BB00000000000000000000A1"),
    ("ApkSignZip.swift", "FF00000000000000000000A2", "BB00000000000000000000A2"),
    ("ApkSigner.swift", "FF00000000000000000000A3", "BB00000000000000000000A3"),
    ("SelfTest.swift", "FF00000000000000000000A4", "BB00000000000000000000A4"),
]

text = open(PBX, encoding="utf-8", newline="").read()
orig = text

added = []

for name, ref, build in FILES:
    if ref in text:
        print("已存在，跳过:", name)
        continue

    # 1) PBXBuildFile
    anchor = "\t\tBB0000000000000000000008 /* AdbKey.swift in Sources */ = {isa = PBXBuildFile; fileRef = FF0000000000000000000008 /* AdbKey.swift */; };\n"
    line = "\t\t%s /* %s in Sources */ = {isa = PBXBuildFile; fileRef = %s /* %s */; };\n" % (build, name, ref, name)
    if anchor not in text:
        sys.exit("找不到 PBXBuildFile 锚点")
    text = text.replace(anchor, anchor + line, 1)

    # 2) PBXFileReference
    anchor = "\t\tFF000000000000000000000E /* CarApps.swift */ = {isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = CarApps.swift; sourceTree = \"<group>\"; };\n"
    line = "\t\t%s /* %s */ = {isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = %s; sourceTree = \"<group>\"; };\n" % (ref, name, name)
    if anchor not in text:
        sys.exit("找不到 PBXFileReference 锚点")
    text = text.replace(anchor, anchor + line, 1)

    # 3) Core group children
    anchor = "\t\t\t\tFF000000000000000000000E /* CarApps.swift */,\n"
    line = "\t\t\t\t%s /* %s */,\n" % (ref, name)
    if anchor not in text:
        sys.exit("找不到 group 锚点")
    text = text.replace(anchor, anchor + line, 1)

    # 4) Sources build phase
    anchor = "\t\t\t\tBB0000000000000000000008 /* AdbKey.swift in Sources */,\n"
    line = "\t\t\t\t%s /* %s in Sources */,\n" % (build, name)
    if anchor not in text:
        sys.exit("找不到 Sources 锚点")
    text = text.replace(anchor, anchor + line, 1)

    added.append(name)

if not added:
    print("没有变化")
    sys.exit(0)

with open(PBX, "w", encoding="utf-8", newline="\n") as f:
    f.write(text)

print("已注册:", added)
print("文件大小:", len(text), "原:", len(orig))
# 简单自检：括号与花括号配平
print("花括号:", text.count("{"), text.count("}"))
print("Sources 条目数:", text.count("in Sources */,"))
