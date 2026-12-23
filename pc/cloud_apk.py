# -*- coding: utf-8 -*-
"""DiPlay 云端 APK 下载。

新清单直接使用 APK 原文件名，下载后校验 SHA-256；
同时兼容旧清单的加密对象（object/nonce）。
最终只把明文 APK 写入系统 temp，推送车机后立即删除。
"""
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import apk_pack
from cloud_remote import R2_ASSETS_BASE, OSS_ASSETS_BASE

MANIFEST_NAME = 'cloud_manifest.json'
CHUNK_SIZE = 1024 * 1024
MAX_RETRIES = 3
USER_AGENT = 'DiPlay/3.0 (Windows)'
# 明文对象名含中文（如 55p-亿连手机互联.apk），只禁路径穿越字符。
_OBJECT_RE = re.compile(r'^[^/\\]{1,200}$')
_SHA256_RE = re.compile(r'^[0-9a-f]{64}$')


class CloudError(Exception):
    pass


def manifest_path(base_dir):
    return os.path.join(base_dir, MANIFEST_NAME)


def _valid_base_url(value):
    value = str(value or '').strip()
    if value.startswith('https://'):
        return value
    if value.startswith('http://127.0.0.1:') or value.startswith('http://localhost:'):
        return value
    return ''


def normalize_manifest(obj):
    """校验并规范化清单对象。

    新清单：files 的键就是 APK 原文件名，条目只需 size/sha256；
    旧清单：条目带 object/nonce，仍按加密对象下载。
    """
    if not isinstance(obj, dict) or obj.get('version') != 1:
        raise CloudError('云端清单版本不支持')
    base_url = _valid_base_url(obj.get('base_url'))
    if not base_url:
        raise CloudError('云端清单 base_url 非法（生产环境必须使用 HTTPS）')
    files = obj.get('files')
    if not isinstance(files, dict) or not files:
        raise CloudError('云端清单为空')

    clean = {}
    for name, entry in files.items():
        if not isinstance(name, str) or not name.lower().endswith('.apk'):
            raise CloudError('云端清单 APK 名称非法：%s' % name)
        if os.path.basename(name) != name:
            raise CloudError('云端清单 APK 名称包含路径：%s' % name)
        if not isinstance(entry, dict):
            raise CloudError('云端清单条目非法：%s' % name)
        object_name = str(entry.get('object') or name)
        if not _OBJECT_RE.match(object_name):
            raise CloudError('云端对象名非法：%s' % name)
        try:
            size = int(entry.get('size'))
        except Exception:
            raise CloudError('云端清单条目损坏：%s' % name)
        digest = str(entry.get('sha256') or '').lower()
        if size <= 0 or not _SHA256_RE.match(digest):
            raise CloudError('云端清单校验信息损坏：%s' % name)

        nonce_raw = entry.get('nonce')
        if nonce_raw in (None, ''):
            nonce = None
        elif isinstance(nonce_raw, (bytes, bytearray)):
            nonce = bytes(nonce_raw)
        else:
            try:
                nonce = bytes.fromhex(str(nonce_raw))
            except Exception:
                raise CloudError('云端清单条目损坏：%s' % name)
        if nonce is not None and len(nonce) != 16:
            raise CloudError('云端清单校验信息损坏：%s' % name)

        clean[name] = {
            'object': object_name,
            'size': size,
            'sha256': digest,
            'nonce': nonce,
        }

    return {
        'version': 1,
        'base_url': base_url.rstrip('/') + '/',
        'alt_base_url': '',
        'files': clean,
    }


def use_r2_source(manifest):
    """把下载源切到 R2，OSS 保留为失败兜底。

    只影响本工具箱自己的下载；线上 manifest.json 的 base_url 仍保持 OSS，
    车机商店（共用同一份清单）不受影响，老车机不会因此升不了级。
    """
    if not manifest:
        return manifest
    result = dict(manifest)
    result['base_url'] = R2_ASSETS_BASE
    result['alt_base_url'] = OSS_ASSETS_BASE
    return result


def load_manifest(base_dir):
    """读取并校验内置清单；没有清单返回 None。"""
    path = manifest_path(base_dir)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, 'r', encoding='utf-8') as f:
            obj = json.load(f)
    except Exception as e:
        raise CloudError('云端清单无法读取：%s' % e)
    return normalize_manifest(obj)


def manifest_names(manifest):
    return set(manifest.get('files', {})) if manifest else set()


def _read_exact(stream, size):
    buf = bytearray()
    while len(buf) < size:
        data = stream.read(size - len(buf))
        if not data:
            break
        buf.extend(data)
    return bytes(buf)


def _download_once(url, entry, name, dest_path, progress, license_key=''):
    key = (apk_pack._file_key(name, entry['nonce'])
           if entry.get('nonce') else None)
    part_path = dest_path + '.part'
    digest = hashlib.sha256()
    received = 0
    chunk_index = 0
    headers = {
        'User-Agent': USER_AGENT,
        'Accept-Encoding': 'identity',
    }
    # 安全加固：Worker 对云端应用资产要求 X-License-Key（商店包在白名单免鉴权）
    if license_key:
        headers['X-License-Key'] = license_key
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            status = getattr(resp, 'status', 200)
            if status != 200:
                raise CloudError('云端返回 HTTP %s' % status)
            declared = resp.headers.get('Content-Length')
            if declared is not None:
                try:
                    if int(declared) != entry['size']:
                        raise CloudError('云端文件大小与清单不一致')
                except ValueError:
                    pass

            with open(part_path, 'wb') as out:
                while True:
                    data = _read_exact(resp, CHUNK_SIZE)
                    if not data:
                        break
                    plain = (apk_pack._crypt_chunk(data, key, chunk_index)
                             if key else data)
                    chunk_index += 1
                    out.write(plain)
                    digest.update(plain)
                    received += len(plain)
                    if progress:
                        progress(received, entry['size'])
        if received != entry['size']:
            raise CloudError('下载不完整：%s/%s 字节' % (received, entry['size']))
        if digest.hexdigest() != entry['sha256']:
            raise CloudError('安装包 SHA-256 校验失败')
        os.replace(part_path, dest_path)
        return dest_path
    except Exception:
        try:
            os.remove(part_path)
        except OSError:
            pass
        raise


def download_apk(manifest, name, dest_path, progress=None, license_key=''):
    """下载一个 APK；按候选源依次尝试，全部失败才报错。

    候选源顺序：base_url（R2）→ alt_base_url（兜底）。
    同一源内部仍做 MAX_RETRIES 次重试。
    license_key 为用户授权码，云端应用资产下载时 Worker 要求此凭证。
    """
    entry = (manifest or {}).get('files', {}).get(name)
    if not entry:
        raise CloudError('云端清单中没有：%s' % name)
    parent = os.path.dirname(os.path.abspath(dest_path))
    os.makedirs(parent, exist_ok=True)

    bases = []
    for candidate in (manifest.get('base_url'), manifest.get('alt_base_url')):
        base = str(candidate or '').strip()
        if base and base not in bases:
            bases.append(base)
    if not bases:
        raise CloudError('云端清单下载地址为空')

    quoted = urllib.parse.quote(entry['object'], safe='')
    last_error = None
    for base in bases:
        url = base + quoted
        for attempt in range(1, MAX_RETRIES + 1):
            try:
                return _download_once(url, entry, name, dest_path, progress, license_key)
            except (urllib.error.URLError, urllib.error.HTTPError) as e:
                last_error = '网络错误：%s' % e
            except CloudError as e:
                last_error = str(e)
            except Exception as e:
                last_error = '下载异常：%s' % e
            if attempt < MAX_RETRIES:
                time.sleep(1.5 * attempt)
        # 这个源整体失败，换下一个候选源
    raise CloudError(last_error or '下载失败')