# -*- coding: utf-8 -*-
"""不依赖抓屏的界面结构检查（开发辅助，不参与打包）。

用途：屏幕锁屏/被遮挡时，直接遍历 Tk 控件树读文本与几何，验证排版改动。
"""
import importlib.util
import os
import sys

import tkinter as tk

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)


def load_module():
    path = os.path.join(BASE, 'DiPlay3.6_offline.py')
    spec = importlib.util.spec_from_file_location('diplay36', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def walk(widget, depth=0, out=None):
    if out is None:
        out = []
    for child in widget.winfo_children():
        text = ''
        try:
            text = str(child.cget('text'))
        except Exception:
            text = ''
        out.append((depth, child.__class__.__name__, text, child))
        walk(child, depth + 1, out)
    return out


def main():
    M = load_module()
    root = tk.Tk()
    M.init_scale(root)
    app = M.ADBToolBox(root)
    root.update_idletasks()
    app.switch_tab('store')
    root.update_idletasks()

    rows = walk(app.store_frame)
    print('=== DiPlay 商店页控件 ===')
    install_btns = []
    for depth, cls, text, w in rows:
        if not text:
            continue
        try:
            y = w.winfo_rooty() - app.store_frame.winfo_rooty()
            h = w.winfo_height()
            wd = w.winfo_width()
        except Exception:
            continue
        print('%s%-10s y=%-4d h=%-3d w=%-4d  %s'
              % ('  ' * depth, cls, y, h, wd, text[:60]))
        if cls == 'Button' and text.startswith('安装'):
            install_btns.append((y, text))

    print()
    print('“安装”按钮数量:', len(install_btns))
    for y, t in install_btns:
        print('  y=%d  %s' % (y, t))

    # 标题行右侧是否还有按钮（head 行 y 应最小）
    ys = [y for y, _ in install_btns]
    assert len(install_btns) == 1, '商店页应只有 1 个安装按钮，实际 %d' % len(install_btns)
    assert 'DiPlay 商店' in install_btns[0][1], '按钮文字应为「安装 DiPlay 商店」'

    # 检查文案一致性
    texts = [t for _, _, t, _ in rows]
    joined = ' '.join(texts)
    btn_texts = [t for _, cls, t, _ in rows if cls == 'Button']
    assert '点「安装 DiPlay 商店」时联网下载' in joined, '灰色说明里的按钮名未同步'
    assert '安装到车机' not in btn_texts, '仍残留「安装到车机」按钮'
    assert '装进车机的商店本身需要激活' in joined, '激活说明未更新'
    print()
    print('结构检查全部通过。')
    root.destroy()
    return 0


if __name__ == '__main__':
    sys.exit(main())
