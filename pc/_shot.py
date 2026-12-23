# -*- coding: utf-8 -*-
"""3.6 界面预览截图生成器（开发辅助脚本，不参与打包）。

用法：
    "D:/Program Files/anaconda/python.exe" _shot.py

会在当前目录生成：
    界面预览.png            操作指南页
    界面预览_直装.png        直装应用页
    界面预览_签名.png        APK 签名页
    界面预览_商店.png        DiPlay 商店页
    界面预览_终端.png        ADB 终端页
（云端页见 _shot_cloud.py，需联网拉真实清单）
"""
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


def grab(win, out_name):
    from PIL import ImageGrab
    # 置顶，避免被其它窗口遮挡
    try:
        win.attributes('-topmost', True)
    except Exception:
        pass
    win.lift()
    win.focus_force()
    win.update_idletasks()
    win.update()
    time.sleep(0.6)
    win.update()
    x = win.winfo_rootx()
    y = win.winfo_rooty()
    w = win.winfo_width()
    h = win.winfo_height()
    img = ImageGrab.grab(bbox=(x, y, x + w, y + h))
    out = os.path.join(BASE, out_name)
    img.save(out)
    try:
        win.attributes('-topmost', False)
    except Exception:
        pass
    print('已生成', out_name, img.size)


def main():
    M = load_module()
    root = tk.Tk()
    M.init_scale(root)
    app = M.ADBToolBox(root)
    root.update_idletasks()
    root.update()
    time.sleep(0.5)

    pages = [
        ('guide', '界面预览.png'),
        ('install', '界面预览_直装.png'),
        ('sign', '界面预览_签名.png'),
        # 云端页由 _shot_cloud.py 生成（它会拉真实线上清单，卡片列表才有内容）
        ('store', '界面预览_商店.png'),
        ('terminal', '界面预览_终端.png'),
    ]
    # 未激活也能查看云端 / 商店页；这里保留未激活态以展示「安装需授权」提示条
    app._licensed = False
    app._refresh_license_marks()
    for tab, name in pages:
        app.switch_tab(tab)
        root.update_idletasks()
        root.update()
        grab(root, name)

    # 追加一张功能激活窗截图（未授权状态下点云端商店）
    app._licensed = False
    app._refresh_license_marks()
    app._request_activation('cloud')
    root.update_idletasks()
    root.update()
    time.sleep(0.4)
    dlg = app._activation
    if dlg is not None:
        try:
            dlg.lift()
            dlg.update()
            grab(dlg, '界面预览_授权激活.png')
        except Exception as e:
            print('激活窗截图失败:', e)

    try:
        root.destroy()
    except Exception:
        pass


if __name__ == '__main__':
    sys.exit(main())
