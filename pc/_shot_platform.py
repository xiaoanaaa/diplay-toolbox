# -*- coding: utf-8 -*-
"""平台选择弹层截图（开发辅助脚本，不参与打包）。"""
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

    # 先选一个平台，让弹层里有高亮项
    app.set_system('一代CS75P')
    root.update()

    app._pick_system()
    root.update()
    time.sleep(0.8)

    popup = app._platform_popup
    if popup is None:
        print('弹层没有打开')
        return 1
    popup.attributes('-topmost', True)
    popup.lift()
    popup.update()
    time.sleep(0.6)

    from PIL import ImageGrab
    x, y = popup.winfo_rootx(), popup.winfo_rooty()
    w, h = popup.winfo_width(), popup.winfo_height()
    ImageGrab.grab(bbox=(x, y, x + w, y + h)).save(
        os.path.join(BASE, '界面预览_平台选择.png'))
    print('已生成 界面预览_平台选择.png  尺寸 %dx%d' % (w, h))
    root.destroy()
    return 0


if __name__ == '__main__':
    sys.exit(main())
