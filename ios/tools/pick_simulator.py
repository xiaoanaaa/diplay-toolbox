# -*- coding: utf-8 -*-
"""从 `xcrun simctl list devices available -j` 的 JSON 里挑一台 iPhone 模拟器。

输出第一台可用 iPhone 的 UDID；找不到则退出码 1。
优先选 iOS 版本最高的运行时。
"""
import json
import re
import sys


def runtime_version(name):
    m = re.search(r"iOS-(\d+)-(\d+)", name)
    if m:
        return (int(m.group(1)), int(m.group(2)))
    m = re.search(r"iOS-(\d+)", name)
    if m:
        return (int(m.group(1)), 0)
    return (0, 0)


def main():
    data = json.load(sys.stdin)
    devices = data.get("devices") or {}
    best = None
    for runtime, devs in devices.items():
        if "iOS" not in runtime:
            continue
        ver = runtime_version(runtime)
        for dev in devs:
            if not (dev.get("isAvailable") if "isAvailable" in dev else True):
                continue
            if not str(dev.get("name", "")).startswith("iPhone"):
                continue
            if best is None or ver > best[0]:
                best = (ver, dev["udid"], dev["name"], runtime)
    if best is None:
        sys.exit(1)
    print(best[1])
    sys.stderr.write("选中 %s / %s / iOS %s\n" % (best[2], best[1], "%d.%d" % best[0]))


if __name__ == "__main__":
    main()
