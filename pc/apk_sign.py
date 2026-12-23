# -*- coding: utf-8 -*-
"""APK 重签名（纯 Python，零第三方依赖）。

与安卓版 ApkSignHelper.java / iOS 版 ApkSigner.swift 同一套规则：
    即时生成 RSA 2048 -> 自签证书（把指定序列号写进 serialNumber）-> V1 + V2
密钥只在内存中存在，签名结束即丢弃，因此不同平台签出来的包只有序列号不同。

零依赖的原因：工具箱 exe 要能单文件分发，不能要求用户装 Android SDK，
也不能把 cryptography 这种 C 扩展打进 exe（会拖慢启动、体积暴涨）。
Ed25519 验签已经是同样思路（cloud_remote.py 里的纯 Python 实现）。

算法细节与官方 apksigner 逐字段比对过（参考 DiPlayIOS/tools/apk_sign_ref.py
与 DiPlayIOS/DiPlay/Core/ApkSignDer.swift）：
    · v1：MANIFEST.MF 每段摘要 + CERT.SF 整清单与逐段摘要 + PKCS#7 detached
    · v2：三段各自按 1MB 分块，但只做一次 0x5a 收尾，块数按三段合计
    · EOCD 里有两个不同的 CD 偏移：写进文件的是真实 CD 位置，参与摘要的是签名块起点
"""
import base64
import hashlib
import os
import random
import struct
import zipfile
import zlib

CREATED_BY = '1.0 (DiPlay工具箱)'
MAX_LINE = 72

# ASN.1 OID
OID_SHA256_WITH_RSA = '1.2.840.113549.1.1.11'
OID_SHA256 = '2.16.840.1.101.3.4.2.1'
OID_RSA_ENCRYPTION = '1.2.840.113549.1.1.1'
OID_PKCS7_SIGNED_DATA = '1.2.840.113549.1.7.2'
OID_PKCS7_DATA = '1.2.840.113549.1.7.1'
OID_COMMON_NAME = '2.5.4.3'
OID_ORGANIZATION_NAME = '2.5.4.10'
OID_ORGANIZATIONAL_UNIT = '2.5.4.11'
OID_COUNTRY_NAME = '2.5.4.6'
OID_STATE_OR_PROVINCE = '2.5.4.8'
OID_LOCALITY_NAME = '2.5.4.7'

# 证书主题：与安卓版完全一致
SUBJECT_PAIRS = (
    (OID_COUNTRY_NAME, 'CN'),
    (OID_STATE_OR_PROVINCE, 'Beijing'),
    (OID_LOCALITY_NAME, 'HaiDian'),
    (OID_ORGANIZATION_NAME, 'WTCL'),
    (OID_ORGANIZATIONAL_UNIT, 'Android'),
    (OID_COMMON_NAME, 'Android'),
)

# SHA-256 的 DigestInfo DER 前缀（RFC 8017 §9.2 notes）
SHA256_DIGEST_INFO = bytes.fromhex('3031300d060960864801650304020105000420')

# APK v2
SIG_ALG_RSA_PKCS1_SHA256 = 0x0103
V2_BLOCK_ID = 0x7109871A
CHUNK = 1024 * 1024


class ApkSignError(Exception):
    pass


# ============================ DER / ASN.1 编码 ============================

def _der_length(n):
    if n < 0x80:
        return bytes([n])
    out = bytearray()
    v = n
    while v > 0:
        out.insert(0, v & 0xFF)
        v >>= 8
    return bytes([0x80 | len(out)]) + bytes(out)


def _der_tlv(tag, content):
    return bytes([tag]) + _der_length(len(content)) + content


def _der_seq(items):
    return _der_tlv(0x30, b''.join(items))


def _der_set(items):
    return _der_tlv(0x31, b''.join(items))


def _der_octet(b):
    return _der_tlv(0x04, b)


def _der_null():
    return _der_tlv(0x05, b'')


def _der_bit_string(b):
    # 首字节是「未使用位数」，证书里的公钥恒为 0
    return _der_tlv(0x03, b'\x00' + b)


def _der_integer(v):
    """DER INTEGER：高位为 1 时必须补 0x00，否则会被当成负数。

    这个坑很隐蔽：证书里的 SPKI 与 v2 签名块里的 SPKI 只要有一个漏了前导 0x00，
    apksigner 就会报「Public key mismatch between certificate and signature record」。
    """
    if v == 0:
        return _der_tlv(0x02, b'\x00')
    out = bytearray()
    n = v
    while n > 0:
        out.insert(0, n & 0xFF)
        n >>= 8
    if out[0] & 0x80:
        out.insert(0, 0x00)
    return _der_tlv(0x02, bytes(out))


def _der_positive_integer(raw):
    b = bytes(raw).lstrip(b'\x00')
    if not b:
        b = b'\x00'
    if b[0] & 0x80:
        b = b'\x00' + b
    return _der_tlv(0x02, b)


def _der_integer_from_hex(hex_str):
    return _der_positive_integer(bytes.fromhex(hex_str))


def _der_oid(dotted):
    parts = [int(x) for x in dotted.split('.')]
    if len(parts) < 2:
        return _der_tlv(0x06, b'')
    body = bytearray([parts[0] * 40 + parts[1]])
    for v in parts[2:]:
        chunk = bytearray([v & 0x7F])
        rest = v >> 7
        while rest > 0:
            chunk.insert(0, (rest & 0x7F) | 0x80)
            rest >>= 7
        body += chunk
    return _der_tlv(0x06, bytes(body))


def _der_printable(s):
    return _der_tlv(0x13, s.encode('utf-8'))


def _der_algorithm(oid_str):
    return _der_seq([_der_oid(oid_str), _der_null()])


def _der_name(pairs):
    rdns = [_der_set([_der_seq([_der_oid(o), _der_printable(v)])]) for o, v in pairs]
    return _der_seq(rdns)


def _der_utc_time(dt):
    """RFC 5280：2050 年以前用 UTCTime（两位年），之后必须用 GeneralizedTime。

    有效期给的是 10000 天，会把 notAfter 顶到 2054 年 —— 若仍用 UTCTime，
    "54" 会被解析成 1954，证书直接变成已过期（踩过一次）。
    """
    if dt.year < 2050:
        return _der_tlv(0x17, dt.strftime('%y%m%d%H%M%SZ').encode('ascii'))
    return _der_tlv(0x18, dt.strftime('%Y%m%d%H%M%SZ').encode('ascii'))


def _der_unwrap(data):
    """剥掉最外层 TLV，返回 (tag, content)。"""
    if len(data) < 2:
        return None, b''
    tag = data[0]
    length = data[1]
    header = 2
    if length & 0x80:
        cnt = length & 0x7F
        if cnt == 0 or len(data) < 2 + cnt:
            return None, b''
        length = 0
        for k in range(cnt):
            length = (length << 8) | data[2 + k]
        header = 2 + cnt
    return tag, data[header:header + length]


def _der_reader_children(data):
    """极简 DER 遍历：返回 [(tag, content)]"""
    out = []
    i = 0
    n = len(data)
    while i + 2 <= n:
        tag = data[i]
        length = data[i + 1]
        header = 2
        if length & 0x80:
            cnt = length & 0x7F
            if cnt == 0 or i + 2 + cnt > n:
                break
            length = 0
            for k in range(cnt):
                length = (length << 8) | data[i + 2 + k]
            header = 2 + cnt
        start = i + header
        if start + length > n:
            break
        out.append((tag, data[start:start + length]))
        i = start + length
    return out


def _der_children_raw(data):
    """同 _der_reader_children，但额外返回每个元素完整的 TLV 字节。

    PKCS#7 的 issuerAndSerialNumber 需要证书里 issuer Name 的**原始 DER 编码**，
    只拿到 content 不够（还要 tag 和长度头）。
    """
    out = []
    i = 0
    n = len(data)
    while i + 2 <= n:
        tag = data[i]
        length = data[i + 1]
        header = 2
        if length & 0x80:
            cnt = length & 0x7F
            if cnt == 0 or i + 2 + cnt > n:
                break
            length = 0
            for k in range(cnt):
                length = (length << 8) | data[i + 2 + k]
            header = 2 + cnt
        start = i + header
        if start + length > n:
            break
        out.append((tag, data[start:start + length], data[i:start + length]))
        i = start + length
    return out


# ============================ RSA（纯 Python） ============================

_SMALL_PRIMES = (
    3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71,
    73, 79, 83, 89, 97, 101, 103, 107, 109, 113, 127, 131, 137, 139, 149, 151,
    157, 163, 167, 173, 179, 181, 191, 193, 197, 199, 211, 223, 227, 229, 233,
    239, 241, 251,
)


def _is_probable_prime(n, rounds=24):
    if n < 2:
        return False
    for p in _SMALL_PRIMES:
        if n % p == 0:
            return n == p
    d = n - 1
    r = 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for _ in range(rounds):
        a = random.randrange(2, n - 1)
        x = pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(r - 1):
            x = x * x % n
            if x == n - 1:
                break
        else:
            return False
    return True


def _gen_prime(bits):
    while True:
        cand = random.getrandbits(bits) | (1 << (bits - 1)) | 1
        skip = False
        for p in _SMALL_PRIMES:
            if cand % p == 0:
                skip = True
                break
        if skip:
            continue
        if _is_probable_prime(cand):
            return cand


def _egcd(a, b):
    if a == 0:
        return b, 0, 1
    g, x, y = _egcd(b % a, a)
    return g, y - (b // a) * x, x


def _inv_mod(a, m):
    g, x, _ = _egcd(a % m, m)
    if g != 1:
        raise ApkSignError('模逆不存在')
    return x % m


class SigningKey(object):
    """只存在于内存的临时 RSA 密钥（与安卓版一致：签完即丢，不落盘）。"""

    def __init__(self, bits=2048, key=None):
        self.bits = bits
        e = 65537
        if key is not None:
            # 复用固定密钥（工具箱自带的五平台 keystore）
            self.n, self.e, self.d, self.p, self.q = key
        else:
            half = bits // 2
            p = _gen_prime(half)
            q = _gen_prime(half)
            while q == p:
                q = _gen_prime(half)
            if p < q:
                p, q = q, p
            self.n = p * q
            self.e = e
            self.d = _inv_mod(e, (p - 1) * (q - 1))
            self.p, self.q = p, q
        self._size = (self.n.bit_length() + 7) // 8

    @staticmethod
    def load_pkcs8(data):
        """解析 PKCS#8 DER 私钥，返回 (n, e, d, p, q)。

        文件结构：
            PrivateKeyInfo ::= SEQUENCE {
                version INTEGER, algorithm AlgorithmIdentifier,
                privateKey OCTET STRING  -- RSAPrivateKey
            }
            RSAPrivateKey ::= SEQUENCE {
                version, n, e, d, p, q, dp, dq, qinv
            }
        """
        _tag, body = _der_unwrap(data)
        items = _der_reader_children(body)
        # items[0]=version, items[1]=AlgorithmIdentifier, items[2]=OCTET STRING
        if len(items) < 3:
            raise ApkSignError('私钥格式不正确（PrivateKeyInfo）')
        _tag, rsa_der = _der_unwrap(items[2][1])
        rsa = _der_reader_children(rsa_der)
        if len(rsa) < 6:
            raise ApkSignError('私钥格式不正确（RSAPrivateKey）')
        nums = [int.from_bytes(c, 'big') for _t, c in rsa[:6]]
        # nums[0]=version, nums[1]=n, nums[2]=e, nums[3]=d, nums[4]=p, nums[5]=q
        return nums[1], nums[2], nums[3], nums[4], nums[5]

    def pkcs1_v15_sha256(self, data):
        """SHA256withRSA（PKCS#1 v1.5）"""
        digest = hashlib.sha256(data).digest()
        di = SHA256_DIGEST_INFO + digest
        if self._size < len(di) + 11:
            raise ApkSignError('密钥太短，无法签名')
        em = b'\x00\x01' + b'\xff' * (self._size - len(di) - 3) + b'\x00' + di
        sig = pow(int.from_bytes(em, 'big'), self.d, self.n)
        return sig.to_bytes(self._size, 'big')

    def public_key_der(self):
        """PKCS#1 RSAPublicKey"""
        return _der_seq([_der_integer(self.n), _der_integer(self.e)])

    def subject_public_key_info(self):
        """SPKI（v2 签名块里用的是这个，不是裸 PKCS#1）"""
        return _der_seq([
            _der_algorithm(OID_RSA_ENCRYPTION),
            _der_bit_string(self.public_key_der()),
        ])


class SelfSignedCertificate(object):
    def __init__(self, serial_hex, key, valid_days=10000, reuse_der=None):
        from datetime import datetime, timedelta
        self.serial_hex = serial_hex
        self.key = key
        self.subject_name = _der_name(SUBJECT_PAIRS)
        if reuse_der:
            # 固定密钥模式：直接复用现成证书的字节，保证指纹与官方包一致，
            # 这样签出来的包能覆盖安装车机上已有的官方包。
            self.der = reuse_der
            self.subject_name = _cert_subject_name(reuse_der) or self.subject_name
            return
        now = datetime.utcnow()
        not_before = _der_utc_time(now - timedelta(days=1))
        not_after = _der_utc_time(now + timedelta(days=valid_days))
        sig_alg = _der_algorithm(OID_SHA256_WITH_RSA)

        tbs = _der_seq([
            _der_tlv(0xA0, _der_integer(2)),          # version [0] EXPLICIT v3
            _der_integer_from_hex(serial_hex),        # serialNumber
            sig_alg,
            self.subject_name,                        # issuer
            _der_seq([not_before, not_after]),        # validity
            self.subject_name,                        # subject
            key.subject_public_key_info(),
        ])
        signature = key.pkcs1_v15_sha256(tbs)
        self.der = _der_seq([tbs, sig_alg, _der_bit_string(signature)])


def _cert_subject_name(cert_der):
    """从 X.509 证书里取 issuer Name 的原始 DER（PKCS#7 的 issuerAndSerialNumber 要用）

    TBSCertificate ::= SEQUENCE {
        version [0] EXPLICIT, serialNumber, signature, issuer, validity,
        subject, subjectPublicKeyInfo, ...
    }
    """
    try:
        _tag, body = _der_unwrap(cert_der)
        items = _der_reader_children(body)
        if not items:
            return b''
        fields = _der_children_raw(items[0][1])
        # 去掉可选的 [0] version 之后：serial(0) sigAlg(1) issuer(2) validity(3) ...
        seq_fields = [f for f in fields if f[0] != 0xA0]
        if len(seq_fields) >= 3:
            return seq_fields[2][2]
    except Exception:
        return b''
    return b''


def _pkcs7_detached(content, key, cert):
    """PKCS#7 detached SignedData（JAR 签名里的 CERT.RSA）"""
    digest_alg = _der_algorithm(OID_SHA256)
    signature = key.pkcs1_v15_sha256(content)
    issuer_and_serial = _der_seq([cert.subject_name,
                                  _der_integer_from_hex(cert.serial_hex)])
    signer_info = _der_seq([
        _der_integer(1),
        issuer_and_serial,
        digest_alg,
        _der_algorithm(OID_RSA_ENCRYPTION),
        _der_octet(signature),
    ])
    signed_data = _der_seq([
        _der_integer(1),
        _der_set([digest_alg]),
        _der_seq([_der_oid(OID_PKCS7_DATA)]),        # detached：只有 OID，无内容
        _der_tlv(0xA0, cert.der),                    # certificates [0] IMPLICIT
        _der_set([signer_info]),
    ])
    return _der_seq([
        _der_oid(OID_PKCS7_SIGNED_DATA),
        _der_tlv(0xA0, signed_data),
    ])


def load_pem_cert(path):
    """读取 PEM 格式的 X.509 证书，返回 DER 字节。"""
    with open(path, 'r', encoding='utf-8', errors='replace') as f:
        text = f.read()
    body = []
    inside = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith('-----BEGIN'):
            inside = True
            continue
        if line.startswith('-----END'):
            break
        if inside:
            body.append(line)
    if not body:
        raise ApkSignError('证书文件为空或格式不对：%s' % path)
    return base64.b64decode(''.join(body))


def cert_serial_hex(cert_der):
    """从 X.509 证书里读序列号（十六进制，小写，无 0x 前缀）。"""
    _tag, body = _der_unwrap(cert_der)
    items = _der_reader_children(body)
    if not items:
        return ''
    fields = _der_reader_children(items[0][1])
    for tag, content in fields:
        if tag == 0x02:
            hex_str = content.hex()
            while hex_str.startswith('00') and len(hex_str) > 2:
                hex_str = hex_str[2:]
            return hex_str
    return ''


def load_keystore(keystore_dir):
    """加载固定密钥目录（private.pk8 + cert.pem）。

    返回 (key, cert_der, serial_hex)；固定密钥签出来的包与官方包指纹一致，
    能覆盖安装车机上已有的官方包。
    """
    pk8 = os.path.join(keystore_dir, 'private.pk8')
    pem = os.path.join(keystore_dir, 'cert.pem')
    if not os.path.isfile(pk8) or not os.path.isfile(pem):
        raise ApkSignError('缺少固定密钥：%s' % keystore_dir)
    with open(pk8, 'rb') as f:
        key = SigningKey.load_pkcs8(f.read())
    cert_der = load_pem_cert(pem)
    serial = cert_serial_hex(cert_der)
    return SigningKey(key=key), cert_der, serial


# ============================ v1（JAR 签名） ============================

def _wrap_line(line):
    """JAR 规范：一行最多 72 字节（含换行），续行以单个空格开头；不能切断 UTF-8 字符"""
    raw = line.encode('utf-8')
    if len(raw) <= MAX_LINE:
        return line
    out = []
    first = True
    while raw:
        limit = MAX_LINE if first else MAX_LINE - 1
        cut = limit
        while cut > 0 and cut < len(raw) and (raw[cut] & 0xC0) == 0x80:
            cut -= 1
        chunk = raw[:cut].decode('utf-8', 'strict')
        out.append(chunk if first else ' ' + chunk)
        raw = raw[cut:]
        first = False
    return '\r\n'.join(out)


def _build_manifest(items):
    """items: [(name, data)] -> (MANIFEST.MF 字节, 各条目段落文本列表)"""
    head = 'Manifest-Version: 1.0\r\nCreated-By: %s\r\n\r\n' % CREATED_BY
    sections = []
    for name, data in items:
        digest = base64.b64encode(hashlib.sha256(data).digest()).decode('ascii')
        sec = (_wrap_line('Name: ' + name) + '\r\n'
               + _wrap_line('SHA-256-Digest: ' + digest) + '\r\n\r\n')
        sections.append(sec)
    return (head + ''.join(sections)).encode('utf-8'), sections


def _build_sf(manifest, items, sections):
    """CERT.SF：整清单摘要 + 每个条目段摘要（apksig 要求逐条存在）"""
    whole = base64.b64encode(hashlib.sha256(manifest).digest()).decode('ascii')
    body = ('Signature-Version: 1.0\r\nCreated-By: %s\r\n'
            'SHA-256-Digest-Manifest: %s\r\n\r\n' % (CREATED_BY, whole))
    for item, sec in zip(items, sections):
        sec_digest = base64.b64encode(
            hashlib.sha256(sec.encode('utf-8')).digest()).decode('ascii')
        body += _wrap_line('Name: ' + item[0]) + '\r\n'
        body += _wrap_line('SHA-256-Digest: ' + sec_digest) + '\r\n\r\n'
    return body.encode('utf-8')


# ============================ ZIP 读写 ============================

def _read_entries(path):
    """按原始顺序读出条目（剔除旧签名），返回 [(name, data, is_stored)]"""
    out = []
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            name = info.filename
            upper = name.upper()
            if upper == 'META-INF/MANIFEST.MF':
                continue
            if upper.startswith('META-INF/') and upper.endswith(
                    ('.SF', '.RSA', '.DSA', '.EC')):
                continue
            if name.endswith('/'):
                continue
            with z.open(info) as f:
                out.append((name, f.read(), info.compress_type == zipfile.ZIP_STORED))
    return out


def _align_extra(base, align):
    """生成 0xD935 对齐 extra，使 (offset + 30 + namelen + len(extra)) % align == 0

    extra 总长必须正好等于 padding 量；而 extra 自身最少 6 字节（id 2 + len 2 + align 2），
    所以 padding 不够时按 align 整数倍往上补，不会破坏对齐。
    """
    pad = (-base) % align
    while pad < 6:
        pad += align
    body_len = pad - 4                       # 减去 id(2) + len(2)
    body = struct.pack('<H', align) + b'\x00' * (body_len - 2)
    return struct.pack('<HH', 0xD935, body_len) + body


def _build_zip(dst, entries):
    """手写 ZIP：严格保持条目顺序与压缩方式，STORED 条目按规则对齐。

    返回 (cd_offset, cd_size, eocd_offset)；v2 签名块要插在 cd_offset 处。
    """
    align_map = {}
    for name, _data, stored in entries:
        if stored:
            align_map[name] = 4096 if name.endswith('.so') else 4

    with open(dst, 'wb') as f:
        offsets = []
        for name, data, stored in entries:
            nb = name.encode('utf-8')
            align = align_map.get(name, 0)
            extra = b''
            if align:
                base = f.tell() + 30 + len(nb)
                extra = _align_extra(base, align)
                if (base + len(extra)) % align != 0:
                    raise ApkSignError('对齐算错：%s' % name)
            if stored:
                comp = data
                method = 0
                crc = zlib.crc32(data) & 0xFFFFFFFF
                csize = len(data)
                usize = len(data)
            else:
                co = zlib.compressobj(6, zlib.DEFLATED, -15)
                comp = co.compress(data) + co.flush()
                method = 8
                crc = zlib.crc32(data) & 0xFFFFFFFF
                csize = len(comp)
                usize = len(data)
            offset = f.tell()
            offsets.append((name, offset, method, csize, usize, crc, extra))
            f.write(struct.pack('<IHHHHHIIIHH', 0x04034B50, 20, 0, method, 0, 0,
                                crc, csize, usize, len(nb), len(extra)))
            f.write(nb)
            f.write(extra)
            if align and f.tell() % align != 0:
                raise ApkSignError('对齐失败：%s' % name)
            f.write(comp)

        cd_offset = f.tell()
        for name, offset, method, csize, usize, crc, extra in offsets:
            nb = name.encode('utf-8')
            f.write(struct.pack('<IHHHHHHIIIHHHHHII', 0x02014B50, 20, 20, 0, method,
                                0, 0, crc, csize, usize, len(nb), len(extra),
                                0, 0, 0, 0, offset))
            f.write(nb)
            # 中央目录必须与本地头写同一份 extra，否则解析方看到的头长度会不一致
            f.write(extra)
        cd_size = f.tell() - cd_offset
        eocd_offset = f.tell()
        f.write(struct.pack('<IHHHHIIH', 0x06054B50, 0, 0, len(offsets),
                            len(offsets), cd_size, cd_offset, 0))
    return cd_offset, cd_size, eocd_offset


# ============================ v2 签名块 ============================

def _lp(b):
    """uint32le 长度前缀"""
    return struct.pack('<I', len(b)) + b


def _chunk_digests(data):
    """把一段数据按 1MB 切块，返回各块摘要（0xa5 || uint32le(len) || data）"""
    out = []
    for i in range(0, len(data), CHUNK):
        piece = data[i:i + CHUNK]
        out.append(hashlib.sha256(
            b'\xa5' + struct.pack('<I', len(piece)) + piece).digest())
    return out


def _content_digest(parts):
    """APK v2 内容摘要。

    关键细节：entries / CD / EOCD 三段**各自**按 1MB 分块，
    但最终只做**一次** 0x5a 收尾，块数按三段合计。不是每段算完再拼哈希。
    """
    all_chunks = []
    for part in parts:
        all_chunks.extend(_chunk_digests(part))
    return hashlib.sha256(
        b'\x5a' + struct.pack('<I', len(all_chunks)) + b''.join(all_chunks)).digest()


def _build_v2_pair_value(digest, key, cert):
    alg = struct.pack('<I', SIG_ALG_RSA_PKCS1_SHA256)
    digests = _lp(alg + _lp(digest))
    certs = _lp(cert.der)
    signed_data = _lp(digests) + _lp(certs) + _lp(b'')
    signature = key.pkcs1_v15_sha256(signed_data)
    signatures = _lp(alg + _lp(signature))
    pubkey = key.subject_public_key_info()
    signer = _lp(signed_data) + _lp(signatures) + _lp(pubkey)
    return _lp(_lp(signer))


def _build_signing_block(pair_value):
    """APK Signing Block：size(8) + pairs + size(8) + magic(16)"""
    pair = (struct.pack('<Q', 4 + len(pair_value))
            + struct.pack('<I', V2_BLOCK_ID) + pair_value)
    size = len(pair) + 8 + 16
    return (struct.pack('<Q', size) + pair
            + struct.pack('<Q', size) + b'APK Sig Block 42')


# ============================ 对外接口 ============================

def _der_children_of(data):
    """data 是一个完整的 TLV，返回它内部的子元素 [(tag, content)]。"""
    _tag, content = _der_unwrap(data)
    if not content:
        return []
    return _der_reader_children(content)


def read_serial(apk_path):
    """读取 APK 内已有证书的序列号（十六进制，无 0x 前缀）；读不到返回空串。"""
    try:
        with zipfile.ZipFile(apk_path) as z:
            names = [n for n in z.namelist()
                     if n.upper().startswith('META-INF/')
                     and n.upper().endswith(('.RSA', '.DSA', '.EC'))]
            if not names:
                return ''
            der = z.read(names[0])
    except Exception:
        return ''
    try:
        # ContentInfo ::= SEQUENCE { contentType OID, content [0] EXPLICIT SignedData }
        fields = _der_children_of(der)
        signed_data_field = None
        for tag, content in fields:
            if tag == 0xA0:
                signed_data_field = content
                break
        if signed_data_field is None:
            return ''
        # SignedData ::= SEQUENCE { version, digestAlgorithms, encapContentInfo,
        #                            certificates [0] IMPLICIT, signerInfos }
        certs = None
        for tag, content in _der_children_of(signed_data_field):
            if tag == 0xA0:
                certs = content
                break
        if certs is None:
            return ''
        cert_list = _der_reader_children(certs)
        if not cert_list:
            return ''
        # Certificate ::= SEQUENCE { tbsCertificate, signatureAlgorithm, signatureValue }
        cert_fields = _der_reader_children(cert_list[0][1])
        if not cert_fields:
            return ''
        # TBSCertificate ::= SEQUENCE { [0] version, serialNumber INTEGER, ... }
        tbs_fields = _der_reader_children(cert_fields[0][1])
        for tag, content in tbs_fields:
            if tag == 0x02:
                hex_str = content.hex()
                while hex_str.startswith('00') and len(hex_str) > 2:
                    hex_str = hex_str[2:]
                return hex_str
    except Exception:
        return ''
    return ''


def resign(src_apk, dst_apk, serial_hex, progress=None, keystore_dir=None):
    """重签名 APK。

    keystore_dir 给定时用固定密钥（工具箱自带五平台 keystore）：
        复用 cert.pem 的证书字节，签出的包与官方包指纹一致，可覆盖安装。
    不给时用即时生成的临时密钥（与安卓版手机工具箱同款逻辑）：
        证书主体相同、序列号相同，但每次密钥都不同。

    返回 {'serial': 序列号, 'entries': 条目数, 'size': 输出字节数}
    """
    fixed = None
    if keystore_dir:
        fixed = load_keystore(keystore_dir)
        fixed_key, fixed_cert_der, fixed_serial = fixed
        serial_hex = serial_hex or fixed_serial
        serial_hex = fixed_serial

    serial_hex = str(serial_hex or '').strip().lower()
    if not serial_hex:
        raise ApkSignError('证书序列号不能为空')
    try:
        int(serial_hex, 16)
    except ValueError:
        raise ApkSignError('证书序列号必须是十六进制')
    if len(serial_hex) % 2:
        serial_hex = '0' + serial_hex
    if not os.path.isfile(src_apk):
        raise ApkSignError('找不到待签名文件：%s' % src_apk)

    def say(text):
        if progress:
            progress(text)

    say('读取安装包条目…')
    entries = _read_entries(src_apk)
    if not entries:
        raise ApkSignError('APK 里没有可签名条目')
    # Android 要求 resources.arsc 必须未压缩，否则整包被拒
    entries = [(n, d, True if n == 'resources.arsc' else s) for n, d, s in entries]

    say('生成 MANIFEST.MF / CERT.SF…')
    manifest, sections = _build_manifest([(n, d) for n, d, _ in entries])
    sf = _build_sf(manifest, [(n, d) for n, d, _ in entries], sections)

    if fixed:
        say('加载平台固定密钥…')
        key = fixed_key
        cert = SelfSignedCertificate(serial_hex, key, reuse_der=fixed_cert_der)
    else:
        say('生成临时 RSA 密钥与自签证书…')
        key = SigningKey()
        cert = SelfSignedCertificate(serial_hex, key)
    pkcs7 = _pkcs7_detached(sf, key, cert)

    signed = list(entries) + [
        ('META-INF/MANIFEST.MF', manifest, False),
        ('META-INF/CERT.SF', sf, False),
        ('META-INF/CERT.RSA', pkcs7, False),
    ]

    say('重写 ZIP…')
    cd_offset, cd_size, eocd_offset = _build_zip(dst_apk, signed)

    say('计算 v2 签名块…')
    with open(dst_apk, 'rb') as f:
        blob = f.read()
    entries_bytes = blob[:cd_offset]
    cd_bytes = blob[cd_offset:cd_offset + cd_size]
    eocd_bytes = blob[eocd_offset:]

    # 两个不同的偏移，容易搞混：
    #   写进文件的 EOCD：cd_offset = 真实 CD 起点（block 之后）
    #   参与摘要的 EOCD：cd_offset = Signing Block 起点（block 之前）
    digest_eocd = bytearray(eocd_bytes)
    struct.pack_into('<I', digest_eocd, 16, cd_offset)
    digest = _content_digest([entries_bytes, cd_bytes, bytes(digest_eocd)])
    block = _build_signing_block(_build_v2_pair_value(digest, key, cert))

    new_cd_offset = cd_offset + len(block)
    file_eocd = bytearray(eocd_bytes)
    struct.pack_into('<I', file_eocd, 16, new_cd_offset)

    with open(dst_apk, 'wb') as f:
        f.write(entries_bytes)
        f.write(block)
        f.write(cd_bytes)
        f.write(bytes(file_eocd))

    say('签名完成')
    return {
        'serial': serial_hex,
        'entries': len(entries),
        'size': os.path.getsize(dst_apk),
    }
