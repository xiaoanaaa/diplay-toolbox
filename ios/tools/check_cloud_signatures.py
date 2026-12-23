# -*- coding: utf-8 -*-
"""核对云端清单：能否被 App 内同一把 Ed25519 公钥验签通过。

复用 DiPlay 项目的 cloud_remote.verify_signed_manifest（纯 Python 实现，不依赖
cryptography），验签逻辑与 iOS 端 RemoteManifest.verify / AppUpdate.verify 一致：
  签名对象 = canonical JSON(payload)（ensure_ascii=False, sort_keys=True, 紧凑分隔符）

顺带验证「不带 ?t= 时 R2 会返回什么」——这是 1.5.4 切 R2 的关键前提。
"""
import json
import os
import sys
import urllib.request

DIPLAY = r"H:/工具箱(1)/工具箱/DiPlay"
sys.path.insert(0, DIPLAY)
import cloud_remote  # noqa: E402

TARGETS = [
    ("R2 商店清单", "https://d12.example.invalid/diplay/apk/manifest.json"),
    ("R2 工具箱更新清单", "https://d12.example.invalid/diplay/toolbox/app_update.json"),
    ("OSS 工具箱更新清单",
     "https://assets.example.invalid/diplay/toolbox/app_update.json"),
]


def fetch(url, bust):
    target = url + ("?t=1700000000000" if bust else "")
    req = urllib.request.Request(target, headers={"User-Agent": "DiPlay-Toolbox"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read().decode("utf-8")


def describe(payload):
    if "files" in payload:
        return "files=%d base_url=%s" % (len(payload["files"]), payload.get("base_url"))
    return "version=%s version_code=%s file=%s" % (
        payload.get("version"), payload.get("version_code"), payload.get("file"))


def check(name, url, bust=True):
    try:
        raw = fetch(url, bust)
    except Exception as exc:
        print("%-22s 拉取失败：%s" % (name, exc))
        return False
    try:
        payload = cloud_remote.verify_signed_manifest(json.loads(raw))
    except Exception as exc:
        print("%-22s 验签失败：%s" % (name, exc))
        return False
    print("%-22s 验签 PASS  %s" % (name, describe(payload)))
    return True


def raw_compare(name, url):
    """看同一地址带/不带 ?t= 的差别（缓存行为）"""
    try:
        plain = json.loads(fetch(url, False))
    except Exception as exc:
        print("%-22s 不带 t= 拉取失败：%s" % (name, exc))
        return
    bumped = json.loads(fetch(url, True))
    p1, p2 = plain.get("payload", {}), bumped.get("payload", {})
    if "files" in p2:
        d1 = "%d 个文件 / generated_at=%s" % (len(p1.get("files", {})), p1.get("generated_at"))
        d2 = "%d 个文件 / generated_at=%s" % (len(p2.get("files", {})), p2.get("generated_at"))
    else:
        d1 = "vc=%s" % p1.get("version_code")
        d2 = "vc=%s" % p2.get("version_code")
    flag = "一致" if d1 == d2 else "★ 不一致"
    print("%-22s 不带 t=：%s" % (name, d1))
    print("%-22s 带 t=  ：%s   %s" % (name, d2, flag))


def main():
    ok = True
    for name, url in TARGETS:
        ok = check(name, url) and ok
    print()
    for name, url in TARGETS:
        raw_compare(name, url)
    print()
    print("公钥:", cloud_remote.PUBLIC_KEY_HEX)
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
