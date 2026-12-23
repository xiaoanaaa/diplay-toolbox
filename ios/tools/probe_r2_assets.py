# -*- coding: utf-8 -*-
"""抽查 R2 上的商店安装包对象是否可下载（模拟 App 的 ?v= 下载路径）。

App 侧下载 URL = base_url + object + "?v=" + object 前 8 位
"""
import json
import sys
import urllib.request

MANIFEST = "https://d12.example.invalid/diplay/apk/manifest.json?t=1700000000000"
SAMPLES = 5


def main():
    req = urllib.request.Request(MANIFEST, headers={"User-Agent": "DiPlay-Toolbox"})
    with urllib.request.urlopen(req, timeout=60) as r:
        payload = json.loads(r.read().decode("utf-8"))["payload"]

    base = payload["base_url"].rstrip("/")
    files = payload["files"]
    names = sorted(files.keys())
    picked = names[:2] + names[len(names) // 2: len(names) // 2 + 1] + names[-2:]
    picked = picked[:SAMPLES]

    bad = 0
    for name in picked:
        obj = files[name]["object"]
        url = "%s/%s?v=%s" % (base, obj, obj[:8])
        r = urllib.request.Request(url, headers={
            "User-Agent": "DiPlay-Toolbox/3.1 (iOS)",
            "Accept-Encoding": "identity",
            "Range": "bytes=0-0",
        })
        try:
            with urllib.request.urlopen(r, timeout=60) as resp:
                chunk = resp.read()
                print("%-28s HTTP %s  首字节 %d  Content-Range=%s"
                      % (name, resp.status, len(chunk),
                         resp.headers.get("Content-Range")))
        except Exception as exc:
            bad += 1
            print("%-28s 下载失败：%s" % (name, exc))

    print("\n抽查 %d 个，失败 %d 个" % (len(picked), bad))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
