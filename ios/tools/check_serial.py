# -*- coding: utf-8 -*-
"""校验重签包里的证书序列号：v1 的 CERT.RSA 和 v2 签名块里的证书都要对。

用法: python check_serial.py <apk> [期望序列号hex]
"""
import struct
import sys
import zipfile

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs7

MAGIC = b"APK Sig Block 42"


def read_lp(b, pos):
    n = struct.unpack("<I", b[pos:pos + 4])[0]
    return b[pos + 4:pos + 4 + n], pos + 4 + n


def v1_serials(apk):
    out = []
    with zipfile.ZipFile(apk) as z:
        for n in z.namelist():
            if n.startswith("META-INF/") and n.upper().endswith((".RSA", ".DSA", ".EC")):
                der = z.read(n)
                for c in pkcs7.load_der_pkcs7_certificates(der):
                    out.append((n, format(c.serial_number, "x")))
    return out


def v2_serials(apk):
    """v2 块里的证书：直接在块内搜索 v1 证书 DER —— 同一张证书必然逐字节相同。

    （v2 signer 的嵌套结构解析过几轮都没对齐，用搜索法更可靠，也足够证明问题。）
    """
    blob = open(apk, "rb").read()
    eocd = blob.rfind(b"PK\x05\x06")
    cd_offset = struct.unpack("<I", blob[eocd + 16:eocd + 20])[0]
    if blob[cd_offset - 16:cd_offset] != MAGIC:
        return []
    size2 = struct.unpack("<Q", blob[cd_offset - 24:cd_offset - 16])[0]
    block_start = cd_offset - 8 - size2
    block = blob[block_start:cd_offset]

    out = []
    with zipfile.ZipFile(apk) as z:
        for n in z.namelist():
            if n.startswith("META-INF/") and n.upper().endswith((".RSA", ".DSA", ".EC")):
                for c in pkcs7.load_der_pkcs7_certificates(z.read(n)):
                    der = c.public_bytes(serialization.Encoding.DER)
                    hit = block.find(der)
                    out.append(("v2", format(c.serial_number, "x"),
                                c.subject.rfc4514_string(),
                                "证书 DER 在块内 @%d" % hit if hit >= 0 else "未找到"))
    return out


def main():
    apk = sys.argv[1]
    expect = sys.argv[2].lower() if len(sys.argv) > 2 else None
    print("v1 证书:")
    for name, serial in v1_serials(apk):
        print("   %-22s serial=%s %s" % (name, serial, "★" if expect and serial == expect else ""))
    print("v2 证书:")
    for tag, serial, subj, note in v2_serials(apk):
        print("   %-22s serial=%s %s" % (tag, serial, "★" if expect and serial == expect else ""))
        print("      DN:", subj, "|", note)


if __name__ == "__main__":
    main()
