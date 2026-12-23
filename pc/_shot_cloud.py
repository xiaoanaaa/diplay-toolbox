# -*- coding: utf-8 -*-
"""云端商店页截图（用真实线上清单填充，开发辅助脚本，不参与打包）。"""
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


def main():
    M = load_module()
    root = tk.Tk()
    M.init_scale(root)
    app = M.ADBToolBox(root)
    root.update()
    time.sleep(0.4)

    try:
        payload = M.cloud_remote.fetch_remote_manifest(timeout=30)
    except Exception as e:
        print('清单拉取失败：', e)
        return 1

    items = []
    for name, entry in (payload.get('files') or {}).items():
        if not name.startswith('wt-'):
            continue
        disp = entry.get('display') or {}
        items.append({
            'file': name,
            'title': disp.get('name') or name,
            'category': disp.get('category') or '',
            'desc': disp.get('desc') or '',
            'version': entry.get('version') or '',
            'package': entry.get('package') or '',
            'size': int(entry.get('size') or 0),
        })
    items.sort(key=lambda it: (it['category'], it['title']))
    app._cloud_payload = payload
    app._show_cloud_items(items, '梧桐')
    root.update_idletasks()
    root.update()
    time.sleep(0.4)

    # 未激活也能查看云端页；保留未激活态以展示「安装需授权」提示条
    app._licensed = False
    app._refresh_license_marks()

    # 选中第二张卡片，验证高亮
    app._select_cloud_item(1)
    root.update_idletasks()
    root.update()
    time.sleep(0.3)

    app.switch_tab('cloud')
    root.update_idletasks()
    root.update()
    time.sleep(0.5)

    from PIL import ImageGrab
    root.attributes('-topmost', True)
    root.lift()
    root.update()
    time.sleep(0.6)
    x, y = root.winfo_rootx(), root.winfo_rooty()
    w, h = root.winfo_width(), root.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(
        os.path.join(BASE, '界面预览_云端.png'))
    print('已生成 界面预览_云端.png，共 %d 个应用' % len(items))
    root.destroy()
    return 0


if __name__ == '__main__':
    sys.exit(main())
