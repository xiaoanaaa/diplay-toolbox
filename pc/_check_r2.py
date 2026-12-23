# -*- coding: utf-8 -*-
"""切 R2 后的端到端自检（只读，不装车机）。"""
import hashlib
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cloud_apk
import cloud_remote

FAIL = []


def ok(msg):
    print('[OK]   ' + msg)


def fail(msg):
    FAIL.append(msg)
    print('[FAIL] ' + msg)


def main():
    # 1. 清单仍从 OSS 拉（车机商店共用同一份，不能动）
    payload = cloud_remote.fetch_remote_manifest(timeout=25)
    if payload.get('base_url', '').startswith(
            'https://assets.example.invalid'):
        ok('清单 base_url 线上仍为 OSS（车机商店不受影响）')
    else:
        fail('线上清单 base_url 被改动：%s' % payload.get('base_url'))

    manifest = cloud_apk.normalize_manifest(payload)
    manifest = cloud_apk.use_r2_source(manifest)

    # 2. 工具箱切到 R2，OSS 留作兜底
    if manifest['base_url'] == cloud_remote.R2_ASSETS_BASE:
        ok('工具箱下载主源已切 R2')
    else:
        fail('下载主源不是 R2：%s' % manifest['base_url'])
    if manifest['alt_base_url'] == cloud_remote.OSS_ASSETS_BASE:
        ok('OSS 保留为失败兜底')
    else:
        fail('兜底源不对：%s' % manifest['alt_base_url'])

    # 3. 授权名单也走 R2，OSS 兜底（与车机商店同一份签名名单）
    if cloud_remote.LICENSE_URL == cloud_remote.R2_LICENSE_URL:
        ok('授权名单主源已切 R2')
    else:
        fail('授权名单主源不是 R2：%s' % cloud_remote.LICENSE_URL)
    if cloud_remote.OSS_LICENSE_URL in cloud_remote.LICENSE_URLS:
        ok('授权名单 OSS 兜底在位')
    else:
        fail('授权名单缺少 OSS 兜底')
    lic_payload = cloud_remote.fetch_license_payload(timeout=25)
    if len(lic_payload.get('licenses') or {}) > 0:
        ok('授权名单 R2 拉取验签通过（%d 条）'
           % len(lic_payload.get('licenses') or {}))
    else:
        fail('授权名单为空')

    # 3b. 远程吊销：云端名单里没有的设备码，即使本地缓存有也不能放行
    import importlib.util
    _spec = importlib.util.spec_from_file_location(
        'diplay36', os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  'DiPlay3.6_offline.py'))
    app = importlib.util.module_from_spec(_spec)
    _spec.loader.exec_module(app)
    cached_wrapper = cloud_remote.fetch_license_wrapper(timeout=25)
    real_payload = cloud_remote.verify_signed_manifest(cached_wrapper)
    entries = real_payload.get('licenses') or {}
    if entries:
        key = sorted(entries)[0]
        original_save = app.save_license_cache
        original_fetch = cloud_remote.fetch_license_payload_ex
        revoked = dict(real_payload)
        revoked['licenses'] = {
            k: v for k, v in entries.items() if k != key
        }
        try:
            app.save_license_cache(cached_wrapper)

            def fake_fetch(*a, **kw):
                import json as _json
                w = {'payload': revoked, 'signature': 'x'}
                return revoked, w

            cloud_remote.fetch_license_payload_ex = fake_fetch
            ok_flag, _msg, _p, _src = app.check_license_cloud_ex(
                key, key, online=True)
            if not ok_flag:
                ok('远程吊销生效：云端移除设备码后缓存授权被拒')
            else:
                fail('远程吊销失效：云端移除设备码后仍放行')
        finally:
            cloud_remote.fetch_license_payload_ex = original_fetch
            app.save_license_cache = original_save
    else:
        fail('授权名单为空，无法验证远程吊销')

    # 4. R2 真实下载 + 解密 + SHA256
    name = 'wt-xbq.apk'
    tmp = tempfile.mkdtemp(prefix='e2e_')
    dst = os.path.join(tmp, name)
    t = time.time()
    try:
        cloud_apk.download_apk(manifest, name, dst,
                               progress=lambda a, b: None)
        entry = manifest['files'][name]
        digest = hashlib.sha256(open(dst, 'rb').read()).hexdigest()
        if digest == entry['sha256']:
            ok('R2 下载解密校验通过（%.1f MB，%.1fs）'
               % (os.path.getsize(dst) / 1048576.0, time.time() - t))
        else:
            fail('R2 下载后 SHA256 与清单不一致')
        if open(dst, 'rb').read(2) == b'PK':
            ok('解密结果为合法 APK')
        else:
            fail('解密结果不是 ZIP')
    except Exception as e:
        fail('R2 下载失败：%s' % e)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    # 5. R2 挂掉时自动降级 OSS
    broken = dict(manifest)
    broken['base_url'] = 'https://invalid-host-xyz-not-exist.invalid/assets/'
    tmp = tempfile.mkdtemp(prefix='e2e2_')
    dst = os.path.join(tmp, name)
    try:
        cloud_apk.download_apk(broken, name, dst,
                               progress=lambda a, b: None)
        entry = broken['files'][name]
        digest = hashlib.sha256(open(dst, 'rb').read()).hexdigest()
        if digest == entry['sha256']:
            ok('R2 不可用时自动降级到 OSS，校验通过')
        else:
            fail('降级下载 SHA256 不一致')
    except Exception as e:
        fail('降级下载失败：%s' % e)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAIL:
        print('失败 %d 项：' % len(FAIL))
        for f in FAIL:
            print('  - ' + f)
        return 1
    print('全部通过')
    return 0


if __name__ == '__main__':
    sys.exit(main())
