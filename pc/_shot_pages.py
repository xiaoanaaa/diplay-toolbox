# -*- coding: utf-8 -*-
"""新版界面截图：商店页 / 云端页（未激活） / ADB 终端页。
开发辅助脚本，不参与打包。"""
import importlib.util
import os
import sys
import time
import tkinter as tk

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)


def load_module():
    path = os.path.join(BASE, 'DiPlay3.6_offline.py')
    spec = importlib.util.spec_from_file_location('diplay36', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def grab(root, name):
    from PIL import ImageGrab
    root.attributes('-topmost', True)
    root.lift()
    root.update()
    time.sleep(0.5)
    x, y = root.winfo_rootx(), root.winfo_rooty()
    w, h = root.winfo_width(), root.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(os.path.join(BASE, name))
    print('已生成', name)


def main():
    M = load_module()
    root = tk.Tk()
    M.init_scale(root)
    app = M.ADBToolBox(root)
    root.update()
    time.sleep(0.5)

    # 未激活态
    app._licensed = False
    app._refresh_license_marks()

    # 云端页：填入真实清单
    try:
        payload = M.cloud_remote.fetch_remote_manifest(timeout=30)
        items = []
        for name, entry in (payload.get('files') or {}).items():
            if not name.startswith('wt-'):
                continue
            disp = entry.get('display') or {}
            items.append({'file': name, 'title': disp.get('name') or name,
                          'category': disp.get('category') or '',
                          'desc': disp.get('desc') or '',
                          'version': entry.get('version') or '',
                          'package': entry.get('package') or '',
                          'size': int(entry.get('size') or 0)})
        items.sort(key=lambda it: (it['category'], it['title']))
        app._cloud_payload = payload
        app._show_cloud_items(items, '梧桐')
    except Exception as e:
        print('清单拉取失败：', e)

    for tab, name in (('store', '界面预览_商店.png'),
                      ('cloud', '界面预览_云端.png'),
                      ('terminal', '界面预览_终端.png')):
        app.switch_tab(tab)
        root.update_idletasks()
        root.update()
        time.sleep(0.5)
        grab(root, name)

    root.destroy()
    return 0


if __name__ == '__main__':
    sys.exit(main())
