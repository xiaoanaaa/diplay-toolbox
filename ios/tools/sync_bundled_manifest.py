# -*- coding: utf-8 -*-
"""把线上云端清单的 payload 落成 iOS 内置兜底清单 cloud_manifest.json，并按 App 侧规则自检。

用法:
    python sync_bundled_manifest.py                # 直接拉线上清单
    python sync_bundled_manifest.py 本地清单.json   # 用已下载的副本

App 侧（RemoteManifest.parsePayload）会校验：
  - version == 1，base_url 为 https
  - 文件名以 .apk 结尾且不含路径分隔符
  - size > 0，sha256 为 64 位小写十六进制
  - object == sha256("<文件名>|<nonce 原始 16 字节>")
"""
import hashlib
import json
import os
import sys
import urllib.request

URL = "https://d12.example.invalid/diplay/apk/manifest.json"
# R2 走 Cloudflare 隧道，必须加时间戳，否则会命中边缘的 404 负缓存 / 旧响应缓存
STAMP = str(int(__import__("time").time() * 1000))
OUT = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "DiPlay", "cloud_manifest.json"
)


def load_raw(argv):
    if len(argv) > 1:
        print("读本地副本:", argv[1])
        return open(argv[1], encoding="utf-8").read()
    print("拉取:", URL)
    req = urllib.request.Request(
        URL + "?t=" + STAMP, headers={"User-Agent": "DiPlay-Toolbox"}
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read().decode("utf-8")


def main():
    raw = load_raw(sys.argv)
    d = json.loads(raw)
    pay = d.get("payload", d)  # 线上是 payload+signature 包裹；本地副本可能已是明文 payload
    files = pay.get("files") or {}
    if not files:
        raise SystemExit("清单没有 files 字段")
    if not str(pay.get("base_url", "")).startswith("https://"):
        raise SystemExit("base_url 非 https，App 会拒绝加载")

    bad = []
    for name, e in files.items():
        if not name.endswith(".apk") or "/" in name or "\\" in name:
            bad.append((name, "文件名非法"))
            continue
        nonce = e.get("nonce", "")
        if len(nonce) != 32:
            bad.append((name, "nonce 长度 %d" % len(nonce)))
            continue
        want = hashlib.sha256(name.encode("utf-8") + b"|" + bytes.fromhex(nonce)).hexdigest()
        if want != e.get("object"):
            bad.append((name, "object != sha256(name|nonce)"))
        if len(e.get("sha256", "")) != 64:
            bad.append((name, "sha256 非法"))
        if int(e.get("size", 0)) <= 0:
            bad.append((name, "size 为 0"))

    pref = {}
    for name in files:
        p = name.split("-")[0]
        pref[p] = pref.get(p, 0) + 1
    print("条目:", len(files), "平台分布:", dict(sorted(pref.items())))
    print("异常:", len(bad))
    for b in bad[:8]:
        print("   ", b)
    if bad:
        raise SystemExit("自检未通过，未写入")

    body = json.dumps(pay, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(body)
    print("已写入:", OUT, os.path.getsize(OUT), "字节")
    print("generated_at:", pay.get("generated_at"))


if __name__ == "__main__":
    main()
