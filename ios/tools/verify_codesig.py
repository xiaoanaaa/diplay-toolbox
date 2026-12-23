# -*- coding: utf-8 -*-
"""深挖 ipa 的 Mach-O 代码签名结构：LC_CODE_SIGNATURE -> SuperBlob -> CodeDirectory。"""
import plistlib
import struct
import zipfile

import sys
IPA = sys.argv[1] if len(sys.argv) > 1 else r"H:/工具箱(1)/输出/DiPlay-1.5.3-adhoc.ipa"
z = zipfile.ZipFile(IPA)
print("=== ipa 全部条目 ===")
for n in z.namelist():
    print("  %-55s %8d" % (n, z.getinfo(n).file_size))

data = z.read("Payload/DiPlay.app/DiPlay")
magic, cpu, sub, ftype, ncmds, sizeofcmds, flags = struct.unpack("<IiiIIII", data[:28])
print("\n=== Mach-O 头 ===")
print("  magic=0x%x ncmds=%d sizeofcmds=%d flags=0x%x" % (magic, ncmds, sizeofcmds, flags))

off = 32
sig_off = sig_size = None
for i in range(ncmds):
    cmd, cmdsize = struct.unpack("<II", data[off:off + 8])
    if cmd == 0x1D:  # LC_CODE_SIGNATURE
        sig_off, sig_size = struct.unpack("<II", data[off + 8:off + 16])
        print("  LC_CODE_SIGNATURE @ file offset %d, size %d" % (sig_off, sig_size))
    off += cmdsize

if sig_off is None:
    raise SystemExit("!! 没有 LC_CODE_SIGNATURE —— 这不是签名过的二进制")

blob = data[sig_off:sig_off + sig_size]
bmagic, blen, bcount = struct.unpack(">III", blob[:12])
print("\n=== 嵌入式签名 SuperBlob ===")
print("  magic=0x%08x (期望 0xfade0cc0) length=%d count=%d" % (bmagic, blen, bcount))

for i in range(bcount):
    btype, boff = struct.unpack(">II", blob[12 + i * 8:20 + i * 8])
    m, ln = struct.unpack(">II", blob[boff:boff + 8])
    names = {0: "CodeDirectory", 2: "Requirements", 5: "Entitlements", 0x10000: "SignatureSlot"}
    tag = names.get(btype, "type%d" % btype)
    print("  slot %-16s magic=0x%08x len=%d" % (tag, m, ln))
    if btype == 0 and m == 0xFADE0C02:
        cd = blob[boff:boff + ln]
        version, cflags, hashOffset, identOffset, nSpecialSlots, nCodeSlots = struct.unpack(">IIIIII", cd[8:32])
        teamOffset = struct.unpack(">I", cd[48:52])[0] if len(cd) >= 52 else 0
        ident = cd[identOffset:cd.index(b"\x00", identOffset)].decode()
        print("    version=0x%x flags=0x%x hashOffset=%d codeSlots=%d specialSlots=%d"
              % (version, cflags, hashOffset, nCodeSlots, nSpecialSlots))
        print("    identifier=%r teamOffset=%d -> teamID=%r"
              % (ident, teamOffset, cd[teamOffset:cd.index(b"\x00", teamOffset)].decode() if teamOffset else ""))
        print("    -> adhoc=%s (flags bit0 即 CS_ADHOC)" % bool(cflags & 0x2))

print("\n=== CodeResources 摘要（前 25 行）===")
cr = z.read("Payload/DiPlay.app/_CodeSignature/CodeResources")
txt = plistlib.loads(cr)
for k in ("files", "files2", "rules", "rules2"):
    if k in txt:
        v = txt[k]
        print("  %s: %d 项 %s" % (k, len(v), list(v)[:4]))
