# -*- coding: utf-8 -*-
"""注册新增 Swift 文件到 Xcode 工程（自动找 UI 组锚点 AboutView.swift）。

用法: python add_ui_file.py CloudView.swift
"""
import re
import sys

PBX = r"H:/工具箱(1)/工具箱/DiPlayIOS/DiPlay.xcodeproj/project.pbxproj"
NAME = sys.argv[1] if len(sys.argv) > 1 else "CloudView.swift"
ANCHOR_NAME = "AboutView.swift"
ANCHOR_REF = "FF0000000000000000000016"
ANCHOR_BUILD = "BB0000000000000000000016"

# 顺延一个未占用的编号
text = open(PBX, encoding="utf-8", newline="").read()

if "/* %s */" % NAME in text:
    print("已存在，跳过:", NAME)
    sys.exit(0)

used = set(int(m, 16) for m in re.findall(r"[FB]B000000000000000000(\w{4})", text))
n = max(used) + 1
ref = "FF000000000000000000%04X" % n
build = "BB000000000000000000%04X" % n

pairs = [
    (
        "\t\t%s /* %s in Sources */ = {isa = PBXBuildFile; fileRef = %s /* %s */; };\n"
        % (ANCHOR_BUILD, ANCHOR_NAME, ANCHOR_REF, ANCHOR_NAME),
        "\t\t%s /* %s in Sources */ = {isa = PBXBuildFile; fileRef = %s /* %s */; };\n"
        % (build, NAME, ref, NAME),
    ),
    (
        "\t\t%s /* %s */ = {isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = %s; sourceTree = \"<group>\"; };\n"
        % (ANCHOR_REF, ANCHOR_NAME, ANCHOR_NAME),
        "\t\t%s /* %s */ = {isa = PBXFileReference; lastKnownFileType = sourcecode.swift; path = %s; sourceTree = \"<group>\"; };\n"
        % (ref, NAME, NAME),
    ),
    (
        "\t\t\t\t%s /* %s */,\n" % (ANCHOR_REF, ANCHOR_NAME),
        "\t\t\t\t%s /* %s */,\n" % (ref, NAME),
    ),
    (
        "\t\t\t\t%s /* %s in Sources */,\n" % (ANCHOR_BUILD, ANCHOR_NAME),
        "\t\t\t\t%s /* %s in Sources */,\n" % (build, NAME),
    ),
]

for anchor, line in pairs:
    if anchor not in text:
        sys.exit("找不到锚点:\n" + anchor)
    text = text.replace(anchor, anchor + line, 1)

open(PBX, "w", encoding="utf-8", newline="\n").write(text)
print("已注册:", NAME, ref, build)
print("花括号:", text.count("{"), text.count("}"))
