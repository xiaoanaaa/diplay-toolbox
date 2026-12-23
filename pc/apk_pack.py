# -*- coding: utf-8 -*-
"""
DiPlay 内置 APK 加密资源包。

用途：
- 发布版只有一个 exe，APK 不再以独立文件出现在发布目录；
- APK 以加密形式附加在 exe 尾部，安装时只解密当前需要的那一个；
- 运行时不会把全部 700MB APK 解压到临时目录。

说明：
- 这是“防止普通用户直接查看/复制 APK”的封装，不是强加密。
  密钥随程序编译，能逆向程序的人仍可能恢复；不要把它当作数字版权保护。
- 包格式：APK 密文 + JSON 元数据 + 72 字节尾部索引。
"""
import hashlib
import hmac
import json
import os
import struct
import sys

MAGIC = b'DIPLAYPK3.0\x00\x00\x00\x00\x00'
PACK_VERSION = 1
FOOTER_STRUCT = struct.Struct('<16sQQQ32s')  # magic, payload, meta, meta_len, meta_hmac
CHUNK_SIZE = 1024 * 1024

# 仅用于资源封装/混淆，必须与构建脚本保持一致。
SECRET = b'4cd0f8d5ae0d832d11088a12591dad0d05ae4e0f6df0ef77d6a247b873249975'


class PackError(Exception):
    pass


def _meta_hmac(meta):
    return hmac.new(SECRET, meta, hashlib.sha256).digest()


def _file_key(name, nonce):
    return hashlib.sha256(
        SECRET + b'|' + nonce + b'|' + name.encode('utf-8')).digest()


def _xor_bytes(a, b):
    n = len(a)
    return (int.from_bytes(a, 'little') ^ int.from_bytes(b, 'little')).to_bytes(n, 'little')


def _crypt_chunk(data, key, chunk_index):
    pad = hashlib.shake_256(
        key + struct.pack('<Q', chunk_index)).digest(len(data))
    return _xor_bytes(data, pad)


def _locate_footer(exe_path, size):
    """定位资源包尾部索引；兼容 signtool 在 exe 末尾追加的证书。"""
    footer_size = FOOTER_STRUCT.size
    if size < footer_size:
        return None
    with open(exe_path, 'rb') as f:
        f.seek(size - footer_size)
        raw = f.read(footer_size)
        if raw[:len(MAGIC)] == MAGIC:
            return size - footer_size

        # 签名证书会被追加到文件末尾，索引会落在末尾之前。
        window = min(size, 4 * 1024 * 1024)
        f.seek(size - window)
        tail = f.read()

    pos = len(tail) - footer_size
    while pos >= 0:
        p = tail.rfind(MAGIC, 0, pos + len(MAGIC))
        if p < 0:
            break
        try:
            magic, payload_offset, meta_offset, meta_len, _ = \
                FOOTER_STRUCT.unpack_from(tail, p)
            footer_abs = size - window + p
            if (magic == MAGIC and 0 <= payload_offset <= meta_offset
                    and meta_offset + meta_len == footer_abs):
                return footer_abs
        except Exception:
            pass
        pos = p - 1
    return None


def has_pack(exe_path):
    try:
        exe_path = os.path.abspath(exe_path)
        size = os.path.getsize(exe_path)
        return _locate_footer(exe_path, size) is not None
    except OSError:
        return False


def find_pack_exe(candidates=None):
    """从候选路径中找出带 DiPlay 资源包的 exe。"""
    if candidates is None:
        candidates = [sys.argv[0]]
        if getattr(sys, 'executable', None):
            candidates.append(sys.executable)
    seen = set()
    for cand in candidates:
        try:
            path = os.path.abspath(cand)
        except Exception:
            continue
        if path in seen:
            continue
        seen.add(path)
        if os.path.isfile(path) and has_pack(path):
            return path
    return None


def read_index(exe_path):
    exe_path = os.path.abspath(exe_path)
    try:
        size = os.path.getsize(exe_path)
    except OSError as e:
        raise PackError('无法读取程序文件：%s' % e)
    if size < FOOTER_STRUCT.size:
        raise PackError('不是 DiPlay 资源包：文件过小')

    footer_offset = _locate_footer(exe_path, size)
    if footer_offset is None:
        raise PackError('不是 DiPlay 资源包：找不到尾部索引')
    with open(exe_path, 'rb') as f:
        f.seek(footer_offset)
        footer = f.read(FOOTER_STRUCT.size)
        magic, payload_offset, meta_offset, meta_len, meta_auth = FOOTER_STRUCT.unpack(footer)
        if magic != MAGIC:
            raise PackError('不是 DiPlay 资源包：标识不匹配')
        if not (0 <= payload_offset <= meta_offset):
            raise PackError('资源包偏移损坏')
        if meta_offset + meta_len != footer_offset:
            raise PackError('资源包元数据长度损坏')
        f.seek(meta_offset)
        meta = f.read(meta_len)

    if not hmac.compare_digest(_meta_hmac(meta), meta_auth):
        raise PackError('资源包元数据校验失败（文件可能被修改）')
    try:
        obj = json.loads(meta.decode('utf-8'))
    except Exception as e:
        raise PackError('资源包元数据无法解析：%s' % e)
    if obj.get('version') != PACK_VERSION:
        raise PackError('资源包版本不支持')
    files = obj.get('files')
    if not isinstance(files, dict) or not files:
        raise PackError('资源包中没有 APK')

    payload_size = meta_offset - payload_offset
    clean = {}
    for name, entry in files.items():
        try:
            off = int(entry['off'])
            entry_size = int(entry['size'])
            digest = str(entry['sha256']).lower()
            nonce = bytes.fromhex(str(entry['nonce']))
        except Exception:
            raise PackError('资源包条目损坏：%s' % name)
        if not name.lower().endswith('.apk') or os.path.basename(name) != name:
            raise PackError('资源包条目名称非法：%s' % name)
        if off < 0 or entry_size < 0 or off + entry_size > payload_size:
            raise PackError('资源包条目越界：%s' % name)
        if len(digest) != 64 or len(nonce) != 16:
            raise PackError('资源包条目校验信息损坏：%s' % name)
        clean[name] = {
            'off': off,
            'size': entry_size,
            'sha256': digest,
            'nonce': nonce,
        }

    return {
        'exe': exe_path,
        'size': size,
        'payload_offset': payload_offset,
        'meta_offset': meta_offset,
        'files': clean,
    }


def _iter_plain(index, name):
    entry = index['files'].get(name)
    if not entry:
        raise PackError('资源包中没有：%s' % name)
    key = _file_key(name, entry['nonce'])
    remaining = entry['size']
    chunk_index = 0
    digest = hashlib.sha256()
    with open(index['exe'], 'rb') as f:
        f.seek(index['payload_offset'] + entry['off'])
        while remaining:
            want = min(CHUNK_SIZE, remaining)
            data = f.read(want)
            if len(data) != want:
                raise PackError('资源包内容不完整：%s' % name)
            plain = _crypt_chunk(data, key, chunk_index)
            digest.update(plain)
            remaining -= len(plain)
            chunk_index += 1
            yield plain
    if digest.hexdigest() != entry['sha256']:
        raise PackError('安装包校验失败：%s' % name)


def verify_apk(exe_path, name, index=None):
    if index is None:
        index = read_index(exe_path)
    for _ in _iter_plain(index, name):
        pass
    return True


def extract_apk(exe_path, name, dest_path, index=None):
    if index is None:
        index = read_index(exe_path)
    parent = os.path.dirname(os.path.abspath(dest_path))
    os.makedirs(parent, exist_ok=True)
    part = dest_path + '.part'
    try:
        with open(part, 'wb') as out:
            for chunk in _iter_plain(index, name):
                out.write(chunk)
        os.replace(part, dest_path)
    except Exception:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    return dest_path


def build_pack(exe_path, apk_paths, progress=None):
    """把 APK 加密追加到 exe 尾部；调用前应是刚构建好的干净 exe。"""
    exe_path = os.path.abspath(exe_path)
    if has_pack(exe_path):
        raise PackError('exe 中已经存在 APK 资源包，请重新构建后再追加')

    entries = {}
    with open(exe_path, 'r+b') as out:
        out.seek(0, os.SEEK_END)
        payload_offset = out.tell()
        for apk_path in apk_paths:
            apk_path = os.path.abspath(apk_path)
            name = os.path.basename(apk_path)
            if name in entries:
                raise PackError('APK 名称重复：%s' % name)
            if not os.path.isfile(apk_path):
                raise PackError('找不到 APK：%s' % apk_path)

            nonce = os.urandom(16)
            key = _file_key(name, nonce)
            offset = out.tell() - payload_offset
            digest = hashlib.sha256()
            size = 0
            chunk_index = 0
            with open(apk_path, 'rb') as src:
                while True:
                    plain = src.read(CHUNK_SIZE)
                    if not plain:
                        break
                    digest.update(plain)
                    out.write(_crypt_chunk(plain, key, chunk_index))
                    size += len(plain)
                    chunk_index += 1
            entries[name] = {
                'off': offset,
                'size': size,
                'sha256': digest.hexdigest(),
                'nonce': nonce.hex(),
            }
            if progress:
                progress(name, size)

        meta = json.dumps(
            {'version': PACK_VERSION, 'files': entries},
            ensure_ascii=True, separators=(',', ':')).encode('utf-8')
        meta_offset = out.tell()
        out.write(meta)
        out.write(FOOTER_STRUCT.pack(
            MAGIC, payload_offset, meta_offset, len(meta), _meta_hmac(meta)))
        out.flush()
        os.fsync(out.fileno())

    return entries
