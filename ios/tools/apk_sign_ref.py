# -*- coding: utf-8 -*-
"""APK 重签名参考实现（Python）。

用途：在 Windows 上把算法跑通、用官方 apksigner 验证，再逐段翻译成 Swift。
规则与安卓版 ApkSignHelper.java 一致：
  即时生成 RSA 2048 -> 自签证书（注入平台序列号）-> V1/V2/V3 -> 关闭 V4

当前实现：ZIP 重写 + X.509 自签 + JAR 签名（V1）。
用法：
  python apk_sign_ref.py --in a.apk --out b.apk --serial ddb66eefd98476f3 [--v2]
"""
import argparse
import base64
import hashlib
import os
import struct
import sys
import zlib
from datetime import datetime, timedelta, timezone

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import NameOID

CREATED_BY = "1.0 (DiPlay工具箱)"
MAX_LINE = 72


# ---------------------------------------------------------------- X.509 自签

def build_cert(serial_hex, days=10000):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "CN"),
        x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, "Beijing"),
        x509.NameAttribute(NameOID.LOCALITY_NAME, "HaiDian"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "WTCL"),
        x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, "Android"),
        x509.NameAttribute(NameOID.COMMON_NAME, "Android"),
    ])
    serial = int(serial_hex, 16)
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(serial)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=days))
        .sign(key, hashes.SHA256())
    )
    return key, cert


# ---------------------------------------------------------------- JAR 清单

def b64(digest):
    return base64.b64encode(digest).decode("ascii")


def wrap_line(line):
    """JAR 规范：每行不超过 72 字节（含换行），续行以单个空格开头。"""
    raw = line.encode("utf-8")
    if len(raw) <= MAX_LINE:
        return line
    out = []
    first = True
    while raw:
        limit = MAX_LINE if first else MAX_LINE - 1
        cut = limit
        # 不要把一个 UTF-8 多字节字符切断
        while cut > 0 and cut < len(raw) and (raw[cut] & 0xC0) == 0x80:
            cut -= 1
        chunk = raw[:cut].decode("utf-8", "strict")
        out.append(chunk if first else " " + chunk)
        raw = raw[cut:]
        first = False
    return "\r\n".join(out)


def build_manifest(entries):
    """entries: [(name, data)] -> (MANIFEST.MF 字节, 各条目段落文本列表)

    段落字节同时用于写文件和算 CERT.SF 的逐条摘要，两边必须完全一致，
    所以这里把段落作为返回值带出去，而不是让调用方再从文本里解析回来
    （从文本回读会被长路径的续行截断名字）。
    """
    head = "Manifest-Version: 1.0\r\nCreated-By: %s\r\n\r\n" % CREATED_BY
    sections = []
    for name, data in entries:
        sec = (wrap_line("Name: " + name) + "\r\n"
               + wrap_line("SHA-256-Digest: " + b64(hashlib.sha256(data).digest()))
               + "\r\n\r\n")
        sections.append(sec)
    return (head + "".join(sections)).encode("utf-8"), sections


def build_sf(manifest, entries, sections):
    """CERT.SF：整清单摘要 + 每个条目段摘要（apksig 要求逐条存在）"""
    lines = [
        "Signature-Version: 1.0",
        "Created-By: " + CREATED_BY,
        "SHA-256-Digest-Manifest: " + b64(hashlib.sha256(manifest).digest()),
        "",
    ]
    for item, sec in zip(entries, sections):
        name = item[0]
        lines.append(wrap_line("Name: " + name))
        lines.append(wrap_line("SHA-256-Digest: " + b64(hashlib.sha256(sec.encode("utf-8")).digest())))
        lines.append("")
    return ("\r\n".join(lines) + "\r\n").encode("utf-8")


def build_pkcs7(sf_bytes, key, cert):
    builder = pkcs7.PKCS7SignatureBuilder().set_data(sf_bytes)
    builder = builder.add_signer(cert, key, hashes.SHA256())
    return builder.sign(
        serialization.Encoding.DER,
        [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.Binary,
         pkcs7.PKCS7Options.NoCapabilities],
    )


# ---------------------------------------------------------------- ZIP 读写

def read_entries(path):
    """按原始顺序读出条目（排除旧签名），返回 [(name, data, is_stored)]"""
    import zipfile

    out = []
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            name = info.filename
            upper = name.upper()
            if upper == "META-INF/MANIFEST.MF":
                continue
            if upper.startswith("META-INF/") and upper.endswith((".SF", ".RSA", ".DSA", ".EC")):
                continue
            if name.endswith("/"):
                continue
            out.append((name, z.read(name), info.compress_type == zipfile.ZIP_STORED))
    return out


def align_extra(size, align):
    """生成 0xD935 对齐 extra，使 (offset + 30 + namelen + len(extra)) % align == 0

    extra 总长必须正好等于 padding 量；而 extra 自身最少 6 字节（id 2 + len 2 + align 2），
    所以 padding 不够时按 align 整数倍往上补，不会破坏对齐。
    """
    pad = (-size) % align
    while pad < 6:
        pad += align
    body_len = pad - 4                      # 减去 id(2) + len(2)
    body = struct.pack("<H", align) + b"\x00" * (body_len - 2)
    return struct.pack("<HH", 0xD935, body_len) + body


def build_zip(dst, entries, align_map):
    """手写 ZIP：严格保持条目顺序与压缩方式，STORED 条目按 align_map 对齐。

    返回 (cd_offset, cd_size, eocd_offset)；v2 签名块要插在 cd_offset 处。
    """
    f = open(dst, "wb")
    offsets = []
    for name, data, stored in entries:
        nb = name.encode("utf-8")
        align = align_map.get(name, 4 if stored else 0)
        extra = b""
        if align:
            # 先按对齐算出需要多少 padding
            base = f.tell() + 30 + len(nb)
            extra = align_extra(base, align)
            if base + len(extra) != f.tell() + 30 + len(nb) + len(extra):
                raise SystemExit("extra 计算异常")
            if (base + len(extra)) % align != 0:
                raise SystemExit("extra 对齐算错: base=%d extra=%d align=%d 余=%d"
                                 % (base, len(extra), align, (base + len(extra)) % align))
        if stored:
            comp = data
            method = 0
            crc = zlib.crc32(data) & 0xFFFFFFFF
            csize = len(data)
            usize = len(data)
        else:
            co = zlib.compressobj(9, zlib.DEFLATED, -15)
            comp = co.compress(data) + co.flush()
            method = 8
            crc = zlib.crc32(data) & 0xFFFFFFFF
            csize = len(comp)
            usize = len(data)
        offset = f.tell()
        offsets.append((name, offset, method, csize, usize, crc, extra))
        f.write(struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0, method, 0, 0,
                            crc, csize, usize, len(nb), len(extra)))
        f.write(nb)
        f.write(extra)
        if align and f.tell() % align != 0:
            raise SystemExit("对齐失败: %s offset=%d align=%d" % (name, f.tell(), align))
        f.write(comp)

    cd_offset = f.tell()
    for name, offset, method, csize, usize, crc, extra in offsets:
        nb = name.encode("utf-8")
        f.write(struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, 0, method, 0, 0,
                            crc, csize, usize, len(nb), len(extra), 0, 0, 0, 0, offset))
        f.write(nb)
        # 中央目录必须与本地头写同一份 extra，否则解析方看到的头长度会不一致
        f.write(extra)
    cd_size = f.tell() - cd_offset
    eocd_offset = f.tell()
    f.write(struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, len(offsets), len(offsets),
                        cd_size, cd_offset, 0))
    f.close()
    return cd_offset, cd_size, eocd_offset


# ---------------------------------------------------------------- v2 签名块

SIG_ALG_RSA_PKCS1_SHA256 = 0x0103
APK_SIG_BLOCK_MAGIC = b"APK Sig Block 42"
V2_BLOCK_ID = 0x7109871A
CHUNK = 1024 * 1024


def lp(b):
    """uint32le 长度前缀"""
    return struct.pack("<I", len(b)) + b


def chunk_digests(data):
    """把一段数据按 1MB 切块，返回各块摘要（0xa5 || uint32le(len) || data）"""
    out = []
    for i in range(0, len(data), CHUNK):
        piece = data[i:i + CHUNK]
        out.append(hashlib.sha256(b"\xa5" + struct.pack("<I", len(piece)) + piece).digest())
    return out


def content_digest(parts):
    """APK v2 内容摘要。

    关键细节（用 apksig 内部实现反推出来的）：entries / CD / EOCD 三段**各自**按 1MB
    分块，但最终只做**一次** 0x5a 收尾，块数按三段合计。不是每段算完再拼哈希。
    """
    all_chunks = []
    for p in parts:
        all_chunks.extend(chunk_digests(p))
    return hashlib.sha256(
        b"\x5a" + struct.pack("<I", len(all_chunks)) + b"".join(all_chunks)).digest()


def build_v2_pair_value(digest, key, cert):
    """v2 块的 pair value：一个 signer"""
    alg = struct.pack("<I", SIG_ALG_RSA_PKCS1_SHA256)
    digests = lp(alg + lp(digest))
    certs = lp(cert.public_bytes(serialization.Encoding.DER))
    signed_data = lp(digests) + lp(certs) + lp(b"")
    signature = key.sign(signed_data, padding.PKCS1v15(), hashes.SHA256())
    signatures = lp(alg + lp(signature))
    pubkey = key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    signer = lp(signed_data) + lp(signatures) + lp(pubkey)
    return lp(lp(signer))


def build_signing_block(pair_value):
    """APK Signing Block：size(8) + pairs + size(8) + magic(16)"""
    pair = struct.pack("<Q", 4 + len(pair_value)) + struct.pack("<I", V2_BLOCK_ID) + pair_value
    size = len(pair) + 8 + 16
    return struct.pack("<Q", size) + pair + struct.pack("<Q", size) + APK_SIG_BLOCK_MAGIC


# ---------------------------------------------------------------- 主流程

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", dest="dst", required=True)
    ap.add_argument("--serial", required=True)
    ap.add_argument("--v2", action="store_true", help="插入 APK Signing Block v2")
    args = ap.parse_args()

    print("读取:", args.src)
    entries = read_entries(args.src)
    # Android 要求 resources.arsc 必须未压缩（STORED）且 4 字节对齐，否则拒绝整个包
    entries = [(n, d, True if n == "resources.arsc" else s) for n, d, s in entries]
    print("条目数:", len(entries), "STORED:", sum(1 for e in entries if e[2]))

    manifest, sections = build_manifest([(n, d) for n, d, _ in entries])
    sf = build_sf(manifest, entries, sections)
    key, cert = build_cert(args.serial)
    rsa_p7 = build_pkcs7(sf, key, cert)
    print("MANIFEST.MF %d 字节 / CERT.SF %d 字节 / CERT.RSA %d 字节"
          % (len(manifest), len(sf), len(rsa_p7)))

    signed = entries + [
        ("META-INF/MANIFEST.MF", manifest, False),
        ("META-INF/CERT.SF", sf, False),
        ("META-INF/CERT.RSA", rsa_p7, False),
    ]
    # resources.arsc 必须 STORED 且 4 字节对齐；.so 若是 STORED 用 4096
    align_map = {}
    for name, data, stored in entries:
        if stored:
            align_map[name] = 4096 if name.endswith(".so") else 4

    cd_offset, cd_size, eocd_offset = build_zip(args.dst, signed, align_map)

    if args.v2:
        blob = open(args.dst, "rb").read()
        entries_bytes = blob[:cd_offset]
        cd_bytes = blob[cd_offset:cd_offset + cd_size]
        eocd_bytes = blob[eocd_offset:]

        # 两个不同的偏移，容易搞混：
        #   写进文件的 EOCD：cd_offset = 真实 CD 起点（block 之后）
        #   参与摘要的 EOCD：cd_offset = Signing Block 起点（block 之前）
        digest_eocd = bytearray(eocd_bytes)
        struct.pack_into("<I", digest_eocd, 16, cd_offset)

        digest = content_digest([entries_bytes, cd_bytes, bytes(digest_eocd)])
        block = build_signing_block(build_v2_pair_value(digest, key, cert))

        new_cd_offset = cd_offset + len(block)
        file_eocd = bytearray(eocd_bytes)
        struct.pack_into("<I", file_eocd, 16, new_cd_offset)

        with open(args.dst, "wb") as f:
            f.write(entries_bytes)
            f.write(block)
            f.write(cd_bytes)
            f.write(bytes(file_eocd))
        print("v2 签名块 %d 字节（插在 %d），文件内 CD 偏移 %d" % (len(block), cd_offset, new_cd_offset))

    print("写出:", args.dst, os.path.getsize(args.dst), "字节, CD@", cd_offset)
    print("证书序列号:", hex(cert.serial_number)[2:])


if __name__ == "__main__":
    main()
