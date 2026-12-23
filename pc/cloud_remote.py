# -*- coding: utf-8 -*-
"""远程签名清单：拉取、Ed25519 验签。

远程清单地址固定，内容由本机 signing/ed25519_private.pem 签名。
exe 只内置公钥，不包含私钥。
"""
import base64
import hashlib
import json
import time
import urllib.error
import urllib.request

# 安全加固 2026-12-22：全部走国内链路，不再使用 OSS / d12（已封禁）。
# 清单（工具箱专用版，base_url=国内链路，签名已重签）：免鉴权可拉取。
MANIFEST_URL = 'https://api.example.invalid/diplay/apk/manifest.json'
CN_BASE = 'https://api.example.invalid/'
R2_MANIFEST_URL = MANIFEST_URL
# APK 下载走国内链路；旧 R2/OSS 常量保留仅为兼容旧调用，实际已不用。
R2_ASSETS_BASE = CN_BASE + 'diplay/apk/assets/'
OSS_ASSETS_BASE = CN_BASE + 'diplay/apk/assets/'
# 授权名单：工具箱独立指纹名单（零明文授权码，工具箱私钥签发）。
LICENSE_URL = CN_BASE + 'diplay/toolbox/licenses_toolbox.json'
OSS_LICENSE_URL = LICENSE_URL
R2_LICENSE_URL = LICENSE_URL
LICENSE_URLS = (LICENSE_URL,)
# 清单验签公钥（线上工具箱清单用 ed25519_private.pem 签发）
PUBLIC_KEY_HEX = '833a8bdcea8b748add49e9cc6706e8890c656795240ec4e73aa67a3b96f9521a'
# 授权名单验签公钥：工具箱独立公钥（ed25519_toolbox_private.pem，与商店隔离）
LICENSE_PUBLIC_KEY_HEX = '79553822893c55c95450f54283806dd1ec71c8446d50f6dcea4f89f51b691781'
TOOL_VERSION = '3.1'
TIMEOUT = 8
MAX_MANIFEST_SIZE = 1024 * 1024
USER_AGENT = 'DiPlay/3.1 (Windows)'


class RemoteManifestError(Exception):
    pass


# ---- Ed25519 验签（纯 Python，避免把 C 扩展和 pycparser 打进 exe） ----
_Q = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _Q - 2, _Q) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)


def _sha512(data):
    return hashlib.sha512(data).digest()


def _bit(value, index):
    return (value[index // 8] >> (index % 8)) & 1


def _xrecover(y):
    xx = (y * y - 1) * pow(_D * y * y + 1, _Q - 2, _Q)
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q:
        x = x * _I % _Q
    if x & 1:
        x = _Q - x
    return x


_BY = 4 * pow(5, _Q - 2, _Q) % _Q
_BX = _xrecover(_BY)
_B = [_BX % _Q, _BY % _Q, 1, _BX * _BY % _Q]


def _edwards(p, q):
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = (y1 - x1) * (y2 - x2) % _Q
    b = (y1 + x1) * (y2 + x2) % _Q
    c = t1 * (2 * _D) * t2 % _Q
    d = z1 * 2 * z2 % _Q
    e = (b - a) % _Q
    f = (d - c) % _Q
    g = (d + c) % _Q
    h = (b + a) % _Q
    return [e * f % _Q, g * h % _Q, f * g % _Q, e * h % _Q]


def _scalarmult(p, e):
    if e == 0:
        return [0, 1, 1, 0]
    q = _scalarmult(p, e // 2)
    q = _edwards(q, q)
    if e & 1:
        q = _edwards(q, p)
    return q


def _encodepoint(p):
    zi = pow(p[2], _Q - 2, _Q)
    x = p[0] * zi % _Q
    y = p[1] * zi % _Q
    bits = [(y >> i) & 1 for i in range(255)] + [x & 1]
    return int.to_bytes(sum(bits[i] << i for i in range(256)), 32, 'little')


def _decodeint(s):
    return sum(2 ** i * _bit(s, i) for i in range(256))


def _hash_to_int(data):
    return sum(2 ** i * _bit(data, i) for i in range(512))


def _decodepoint(s):
    y = sum(2 ** i * _bit(s, i) for i in range(255))
    x = _xrecover(y)
    if x & 1 != _bit(s, 255):
        x = _Q - x
    p = [x, y, 1, x * y % _Q]
    # 验证点在曲线上
    if (p[1] * p[1] - p[0] * p[0] - 1 -
            _D * p[0] * p[0] * p[1] * p[1]) % _Q:
        raise RemoteManifestError('远程清单公钥/签名点非法')
    return p


def _verify_ed25519(public_key, message, signature):
    if len(public_key) != 32 or len(signature) != 64:
        return False
    try:
        r = _decodepoint(signature[:32])
        a = _decodepoint(public_key)
        s = _decodeint(signature[32:])
        if s >= _L:
            return False
        h = _hash_to_int(_sha512(_encodepoint(r) + public_key + message))
        left = _encodepoint(_scalarmult(_B, s))
        right = _encodepoint(_edwards(r, _scalarmult(a, h)))
        return left == right
    except Exception:
        return False


def canonical_payload(payload):
    return json.dumps(
        payload, ensure_ascii=False, sort_keys=True,
        separators=(',', ':')).encode('utf-8')


def _version_tuple(value):
    parts = []
    for item in str(value or '0').split('.'):
        try:
            parts.append(int(item))
        except ValueError:
            parts.append(0)
    return tuple(parts)


def ensure_compatible(payload):
    required = str(payload.get('min_tool_version') or '0')
    if _version_tuple(required) > _version_tuple(TOOL_VERSION):
        raise RemoteManifestError(
            '远程清单要求工具箱 %s 及以上，请更新程序' % required)


def verify_signed_manifest(wrapper, public_key_hex=None):
    """验证签名并返回 payload；签名失败抛 RemoteManifestError。
    public_key_hex 不传时用清单公钥；授权名单须显式传 LICENSE_PUBLIC_KEY_HEX。"""
    if not isinstance(wrapper, dict):
        raise RemoteManifestError('远程清单格式错误')
    payload = wrapper.get('payload')
    signature = wrapper.get('signature')
    if not isinstance(payload, dict) or not isinstance(signature, str):
        raise RemoteManifestError('远程清单缺少 payload 或 signature')
    try:
        sig = base64.b64decode(signature, validate=True)
    except Exception:
        raise RemoteManifestError('远程清单签名编码错误')
    try:
        public_key = bytes.fromhex(public_key_hex or PUBLIC_KEY_HEX)
    except Exception:
        raise RemoteManifestError('内置公钥非法')
    if not _verify_ed25519(public_key, canonical_payload(payload), sig):
        raise RemoteManifestError('远程清单签名校验失败')
    return payload


def fetch_remote_manifest(timeout=TIMEOUT, url=None):
    """从固定地址拉取远程清单并验签；url 仅供本机诊断覆盖。"""
    url = str(url or MANIFEST_URL)
    url += ('&' if '?' in url else '?') + ('t=%d' % int(time.time()))
    req = urllib.request.Request(url, headers={
        'User-Agent': USER_AGENT,
        'Cache-Control': 'no-cache',
        'Pragma': 'no-cache',
        'Accept': 'application/json',
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if getattr(resp, 'status', 200) != 200:
                raise RemoteManifestError(
                    '远程清单 HTTP %s' % getattr(resp, 'status', '?'))
            data = resp.read(MAX_MANIFEST_SIZE + 1)
    except urllib.error.HTTPError as e:
        raise RemoteManifestError('远程清单 HTTP %s' % e.code)
    except Exception as e:
        raise RemoteManifestError('远程清单下载失败：%s' % e)
    if len(data) > MAX_MANIFEST_SIZE:
        raise RemoteManifestError('远程清单过大')
    try:
        wrapper = json.loads(data.decode('utf-8'))
    except Exception as e:
        raise RemoteManifestError('远程清单 JSON 解析失败：%s' % e)
    payload = verify_signed_manifest(wrapper)
    ensure_compatible(payload)
    return payload


def _fetch_license_wrapper_once(timeout, url):
    """从单个地址拉取授权名单原文（含 payload + signature），不验签。"""
    url = str(url)
    url += ('&' if '?' in url else '?') + ('t=%d' % int(time.time()))
    req = urllib.request.Request(url, headers={
        'User-Agent': USER_AGENT,
        'Cache-Control': 'no-cache',
        'Pragma': 'no-cache',
        'Accept': 'application/json',
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(MAX_MANIFEST_SIZE + 1)
    except urllib.error.HTTPError as e:
        raise RemoteManifestError('授权名单 HTTP %s' % e.code)
    except Exception as e:
        raise RemoteManifestError('授权名单下载失败：%s' % e)
    if len(data) > MAX_MANIFEST_SIZE:
        raise RemoteManifestError('授权名单过大')
    try:
        return json.loads(data.decode('utf-8'))
    except Exception as e:
        raise RemoteManifestError('授权名单 JSON 解析失败：%s' % e)


def fetch_license_wrapper(timeout=TIMEOUT, url=None):
    """拉取授权名单原文；默认 R2 优先、OSS 兜底，url 参数仅供诊断指定单源。"""
    if url:
        return _fetch_license_wrapper_once(timeout, url)
    errors = []
    for candidate in LICENSE_URLS:
        try:
            return _fetch_license_wrapper_once(timeout, candidate)
        except Exception as e:
            errors.append('%s: %s' % (str(candidate).split('/')[2], e))
    raise RemoteManifestError('授权名单所有源均失败：' + '；'.join(errors))


def fetch_license_payload_ex(timeout=TIMEOUT, url=None):
    """拉取并验签云端授权名单；每个候选源都验签，防止旧源返回坏数据。

    返回 (payload, wrapper)，wrapper 原样用于断网缓存。失败抛 RemoteManifestError。
    """
    if url:
        wrapper = _fetch_license_wrapper_once(timeout, url)
        return verify_signed_manifest(wrapper, LICENSE_PUBLIC_KEY_HEX), wrapper
    errors = []
    for candidate in LICENSE_URLS:
        try:
            wrapper = _fetch_license_wrapper_once(timeout, candidate)
            return verify_signed_manifest(wrapper, LICENSE_PUBLIC_KEY_HEX), wrapper
        except Exception as e:
            errors.append('%s: %s' % (str(candidate).split('/')[2], e))
    raise RemoteManifestError('授权名单拉取/验签失败：' + '；'.join(errors))


def fetch_license_payload(timeout=TIMEOUT, url=None):
    """拉取并验签云端授权名单，返回 payload（含 licenses 字典）。"""
    payload, _wrapper = fetch_license_payload_ex(timeout=timeout, url=url)
    return payload


def fetch_license_manifest(timeout=TIMEOUT, url=None):
    """兼容旧调用名：拉取并验签云端授权名单，返回 payload。"""
    return fetch_license_payload(timeout=timeout, url=url)