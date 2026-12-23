#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把模拟器版 .app zip 推到 Appetize，拿到一个可在浏览器里点开的链接。

官方约束（docs.appetize.io/rest-api/v1/create-new-app）：
  POST https://api.appetize.io/v1/apps
  X-API-KEY: <token>
  Content-Type: application/json
  body 只有 url（公网可访问的 zip），不收文件本体。

用法：
  python appetize_upload.py --token XXX --zip H:/工具箱(1)/输出/DiPlay-sim.zip
  python appetize_upload.py --token XXX --url https://example.com/app.zip --note "DiPlay 1.5.3"
"""
import argparse
import json
import os
import subprocess
import sys
import urllib.request
import urllib.error

OSSUTIL = r"H:/工具箱(1)/工具箱/DiPlay/ossutil-2.4.1-windows-amd64/ossutil.exe"
OSS_CONFIG = r"-c H:/工具箱(1)/工具箱/DiPlay/ossutil-2.4.1-windows-amd64/config"
BUCKET = "oss://diplaystore"
PUBLIC_BASE = "https://assets.example.invalid"
API = "https://api.appetize.io/v1/apps"


def oss_put(local_zip, key):
    """传 OSS 并返回公网 URL。key 形如 diplay/apk/tmp/xxx.zip"""
    cmd = [OSSUTIL, "cp", local_zip, "%s/%s" % (BUCKET, key),
           "--force"] + OSS_CONFIG.split()
    print("→ 上传 OSS:", " ".join(cmd[:4]))
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (r.stdout or "") + (r.stderr or "")
    # ossutil 有时成功也返回非 0（进度条/统计解析），以对象是否可访问为准
    if r.returncode != 0:
        print(out[-800:])
    return "%s/%s" % (PUBLIC_BASE, key)


def check_url(url):
    req = urllib.request.Request(url, method="HEAD")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.status, resp.headers.get("Content-Length")


def create_app(token, url, note, timeout, time_limit, run_permission):
    body = {
        "url": url,
        "platform": "ios",
        "fileType": "zip",
        "note": note,
    }
    if timeout:
        body["timeout"] = timeout
    if time_limit:
        body["timeLimit"] = time_limit
    if run_permission:
        # 免费档可能就是 authenticated；失败会回显原因，不猜
        body["appPermissions"] = {"run": run_permission}

    data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(API, data=data, method="POST")
    req.add_header("X-API-KEY", token)
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=300) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        print("HTTP %d: %s" % (e.code, raw[:600]))
        if e.code in (401, 403):
            print("\n提示：token 无效或没有上传权限。到 appetize.io → Account → API token 重新取一次。")
        if "permission" in raw.lower() or "plan" in raw.lower():
            print("\n提示：appPermissions 可能不被当前套餐允许，去掉 --run-permission 再试。")
        raise SystemExit(1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--token", required=True, help="Appetize API token")
    ap.add_argument("--zip", help="本地模拟器 .app 的 zip")
    ap.add_argument("--url", help="已有公网 zip 地址（与 --zip 二选一）")
    ap.add_argument("--key", default="diplay/apk/tmp/DiPlay-sim.zip", help="上传到 OSS 的对象名")
    ap.add_argument("--note", default="DiPlay iOS 模拟器版")
    ap.add_argument("--timeout", type=int, default=180, help="无操作多久自动结束（秒）")
    ap.add_argument("--time-limit", type=int, default=300, help="单次会话最长（秒）")
    ap.add_argument("--run-permission", default="public",
                    help="谁能运行：public / authenticated；留空则不传")
    args = ap.parse_args()

    if not args.zip and not args.url:
        ap.error("要么给 --zip，要么给 --url")

    url = args.url
    if not url:
        if not os.path.isfile(args.zip):
            raise SystemExit("找不到文件: %s" % args.zip)
        url = oss_put(args.zip, args.key)
        print("→ 公网地址:", url)

    status, length = check_url(url)
    print("→ HEAD %s  status=%s  length=%s" % (url, status, length))
    if status != 200 or not length or int(length) < 100_000:
        raise SystemExit("公网地址拿不到完整文件，Appetize 也拉不到，先修这个")

    status, js = create_app(args.token, url, args.note, args.timeout,
                            args.time_limit, args.run_permission)
    key = js.get("publicKey")
    print("\n创建成功  status=%s  versionCode=%s" % (status, js.get("versionCode")))
    print("publicKey :", key)
    print("可点链接  : https://appetize.io/app/%s" % key)
    print("嵌入链接  : https://appetize.io/embed/%s" % key)
    print("（免费档 30 分钟/月，单次会话到时自动结束，重新点开即可）")


if __name__ == "__main__":
    main()
