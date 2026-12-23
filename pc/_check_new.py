# -*- coding: utf-8 -*-
"""新功能自检：商店页描述、授权状态条、启动应用按钮、应用导出按钮。
开发辅助脚本，不参与打包。"""
import importlib.util
import os
import sys
import time
import tkinter as tk

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

FAILED = []


def ok(msg):
    print('[OK]   ' + msg)


def fail(msg):
    FAILED.append(msg)
    print('[FAIL] ' + msg)


def load_module():
    path = os.path.join(BASE, 'DiPlay3.6_offline.py')
    spec = importlib.util.spec_from_file_location('diplay36', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def all_texts(frame):
    out = []

    def walk(w, depth=0):
        if depth > 4:
            return
        try:
            out.append(str(w.cget('text')))
        except Exception:
            pass
        try:
            for c in w.winfo_children():
                walk(c, depth + 1)
        except Exception:
            pass

    for w in frame.winfo_children():
        walk(w)
    return out


def buttons_of(frame):
    res = []
    for w in frame.winfo_children():
        for c in w.winfo_children():
            for cc in c.winfo_children():
                if cc.__class__.__name__ == 'Button':
                    res.append(cc)
    return res


def main():
    M = load_module()
    root = tk.Tk()
    M.init_scale(root)
    app = M.ADBToolBox(root)
    root.update()
    time.sleep(0.4)

    # ---------- 1. 商店页描述 ----------
    app.switch_tab('store')
    root.update_idletasks()
    store_text = ' '.join(all_texts(app.store_frame))
    if '商店内含投屏' not in store_text:
        print('     [调试] 商店页文本：', store_text[:300])
    if '安装包约 23 MB' in store_text or '不随工具箱打包' in store_text:
        fail('商店页还留着安装包描述')
    else:
        ok('商店页已删掉安装包描述')
    if '商店内含投屏、互联、音乐、导航等应用' in store_text:
        ok('商店页保留功能介绍')
    else:
        fail('商店页功能介绍丢了')

    # ---------- 2. 授权状态条 ----------
    app.switch_tab('cloud')
    root.update_idletasks()
    app._licensed = False
    app._update_cloud_license_bar()
    root.update_idletasks()
    bar = app.cloud_license_bar
    if not bar.winfo_ismapped():
        fail('未激活时授权状态条没显示')
    else:
        ok('未激活：授权状态条常驻显示')
    lbl = app._license_bar_label.cget('text')
    if '可查看，安装需授权激活' not in lbl:
        fail('未激活文案不对：%s' % lbl)
    else:
        ok('未激活文案：%s' % lbl)
    if not app._license_bar_btn.winfo_ismapped():
        fail('未激活时「去激活」按钮没显示')
    else:
        ok('未激活时「去激活」按钮在')

    app._licensed = True
    app._update_cloud_license_bar()
    root.update_idletasks()
    lbl2 = app._license_bar_label.cget('text')
    if '已授权' not in lbl2:
        fail('已激活文案不对：%s' % lbl2)
    else:
        ok('已激活文案：%s' % lbl2)
    if not app.cloud_license_bar.winfo_ismapped():
        fail('已激活时授权状态条被隐藏了（应常驻）')
    else:
        ok('已激活：授权状态条仍然常驻（不再消失）')

    # ---------- 3. 启动应用按钮 ----------
    app._licensed = False
    app._last_launch_pkg = ''
    app._last_launch_name = ''
    app._sync_launch_buttons()
    root.update_idletasks()
    pages = (('直装应用', app.install_frame), ('APK 签名', app.sign_frame),
             ('云端商店', app.cloud_frame), ('DiPlay 商店', app.store_frame))
    for name, frame in pages:
        labels = [str(b.cget('text')) for b in buttons_of(frame)]
        if '启动应用' not in labels:
            fail('%s 页没有「启动应用」按钮：%s' % (name, labels))
        else:
            ok('%s 页有「启动应用」按钮' % name)
    states = set(str(b.cget('state')) for b in app._launch_btns)
    if states != {'disabled'}:
        fail('没安装时启动按钮应置灰，实际 %s' % states)
    else:
        ok('没装过应用时「启动应用」置灰')

    app._set_launch_target('com.shihab.diplay', 'DiPlay 投屏')
    root.update_idletasks()
    states = set(str(b.cget('state')) for b in app._launch_btns)
    if states != {'normal'}:
        fail('装完后启动按钮应可用，实际 %s' % states)
    else:
        ok('装完后「启动应用」变为可用')
    if app._launch_target() != 'com.shihab.diplay':
        fail('启动目标不对：%s' % app._launch_target())
    else:
        ok('启动目标 = com.shihab.diplay')

    # ---------- 4. 应用导出按钮 ----------
    app.switch_tab('terminal')
    root.update_idletasks()
    labels = [str(b.cget('text')) for b in buttons_of(app.terminal_frame)]
    if '导出应用' not in labels:
        fail('ADB 终端页没有「导出应用」按钮：%s' % labels)
    else:
        ok('ADB 终端页有「导出应用」按钮')

    # ---------- 5. 刷新清单不弹激活窗 ----------
    app._activation = None
    app.refresh_cloud_list()
    time.sleep(1.2)
    root.update()
    if app._activation is not None:
        fail('刷新清单不该弹激活窗')
        try:
            app._activation.destroy()
        except Exception:
            pass
    else:
        ok('刷新清单不弹激活窗（查看免费）')

    # ---------- 6. 安装才拦 ----------
    app._cloud_items = [{'file': 'wt-xbq.apk', 'title': '测试', 'category': '',
                         'desc': '', 'version': '', 'package': 'com.test.x',
                         'size': 1}]
    app._cloud_selected = 0
    app.install_cloud_app()
    root.update()
    if app._activation is None:
        fail('未激活时安装应弹激活窗')
    else:
        ok('未激活时下载安装会弹激活窗')
        feat = getattr(app, '_license_bar_feature', '云端商店')
        try:
            app._activation.destroy()
        except Exception:
            pass
        app._activation = None

    root.destroy()
    print()
    if FAILED:
        print('失败 %d 项：' % len(FAILED))
        for f in FAILED:
            print('  -', f)
        return 1
    print('新功能自检全部通过。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
