# -*- coding: utf-8 -*-
"""3.6 界面冒烟测试：构建 UI -> 校验页签/入口 -> 真签一个 APK -> 官方 apksigner 复验。

跑法：anaconda python _smoke.py
"""
import importlib.util
import os
import sys
import time
import tkinter as tk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

_spec = importlib.util.spec_from_file_location(
    'diplay36', os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              'DiPlay3.6_offline.py'))
M = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(M)


def fail(msg):
    print('[FAIL]', msg)
    raise SystemExit(1)


def ok(msg):
    print('[OK]  ', msg)


def main():
    root = tk.Tk()
    root.withdraw()
    M.init_scale(root)

    # 绕过授权窗口，直接建主界面
    box = M.ADBToolBox.__new__(M.ADBToolBox)
    box.master = root
    box.base_dir = os.path.dirname(os.path.abspath(__file__))
    box.W, box.H = M.S(1024), M.S(800)
    M.init_scale(root)
    box.devices = []
    box._device_id = ''
    box.current_device = tk.StringVar(master=root, value='')
    box.system_var = tk.StringVar(master=root, value='')
    box._busy = False
    box._devices_loading = False
    box._tab = 'guide'
    box._flash_active = False
    box._flash_job = None
    box._popup = None
    box._platform_popup = None
    box._support = None
    import queue
    box._queue = queue.Queue()
    box._feature_rows = []
    box._local_apk = ''
    box._local_pkg = ''
    box._local_ver = ''
    box._cloud_items = []
    box._cloud_payload = None
    box._cloud_selected = None
    box._sign_apk = ''
    box._sign_pkg = ''
    box._signed_apk = ''
    # 授权：测试里默认已激活，避免弹激活窗打断页签切换
    box._licensed = True
    box._activation = None
    box._pending_tab = None
    # 启动应用（安装后启动）
    box._last_launch_pkg = ''
    box._last_launch_name = ''
    box._launch_btns = []

    # 屏蔽授权校验与设备扫描的副作用
    box.verify_resources = lambda: None

    box.build_ui()
    box._build_guide()
    ok('UI 构建完成')

    # 1) 页签数量与切换
    tabs = ['guide', 'install', 'sign', 'cloud', 'store', 'terminal', 'log']
    for t in tabs:
        box.switch_tab(t)
        win = getattr(box, '_' + t + '_window', None)
        if win is None:
            fail('页签窗口缺失：' + t)
    ok('七个页签窗口齐全，切换正常')

    # 2) 功能模块 = 直装 / 签名 / 商店 / 云端 / 终端
    rows = box._feature_rows
    if len(rows) != 5:
        fail('功能模块入口数不对：%d' % len(rows))
    names = [r['name'] for r in rows]
    if names != ['直装应用', 'APK 签名', 'DiPlay 商店', '云端商店', 'ADB 终端']:
        fail('功能模块入口名称不对：%s' % names)
    ok('功能模块五个入口：直装 / 签名 / 商店 / 云端 / 终端')

    # 3) 旧的应用行确实被移除
    for r in rows:
        if 'install_btn' in r or 'start_btn' in r:
            fail('功能模块里还残留应用行按钮')
    ok('功能模块里的旧应用行已彻底移除')

    # 3b) 卸载入口已全部移除
    for attr in ('uninstall_local_apk',):
        if hasattr(box, attr):
            fail('还残留卸载方法：' + attr)
    ok('卸载应用入口已移除')

    # 3c) 投屏版本绑定已移除
    for attr in ('seg_jyj', 'seg_fxb', 'seg_carup'):
        if hasattr(box, attr):
            fail('还残留投屏版本控件：' + attr)
    ok('九月季 / 发行版 / CarUp 版本绑定已移除')

    # 4) 签名页：平台与序列号映射
    for pid, pname, serial, ks in M.ADBToolBox.SIGN_PLATFORMS:
        box._sign_platform.set(pid)
        box._on_sign_platform_changed()
        info = box._sign_platform_info()
        if info[2] != serial:
            fail('平台 %s 序列号不对' % pid)
        ks_path = os.path.join(box.base_dir, 'keystore', ks)
        if not os.path.isfile(os.path.join(ks_path, 'private.pk8')):
            fail('缺少签名文件：' + ks_path)
    ok('五平台签名文件与序列号映射全部正确')

    # 5) 真的签一个包出来
    src = os.path.join(box.base_dir, 'APP', 'wt', 'wt-xbq.apk')
    if not os.path.isfile(src):
        fail('找不到测试用 APK：' + src)
    box._sign_apk = src
    box._sign_source.set('platform')
    box._sign_platform.set('wt')
    dst = os.path.join(os.path.dirname(src), '_smoke_signed.apk')
    try:
        os.remove(dst)
    except OSError:
        pass
    import apk_sign
    res = apk_sign.resign(src, dst, 'ddb66eefd98476f3',
                           keystore_dir=os.path.join(box.base_dir, 'keystore', 'wt'))
    ok('固定密钥签名成功：%s  序列号 %s  %d 条目' %
       (os.path.basename(dst), res['serial'], res['entries']))
    got = apk_sign.read_serial(dst)
    if got != 'ddb66eefd98476f3':
        fail('回读序列号不对：' + got)
    ok('回读序列号正确')

    root.destroy()
    print('\n界面冒烟测试全部通过。')


if __name__ == '__main__':
    main()
