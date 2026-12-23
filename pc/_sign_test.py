# -*- coding: utf-8 -*-
"""3.6 签名页交互回归测试（开发辅助脚本，不参与打包）。

覆盖：
  · FlatRadio 点击切换选中态、回调触发；
  · 切换签名来源时提示文案与序列号标签随之更新；
  · 切换平台时序列号随之更新；
  · 固定密钥签名真实产出可安装的 APK。
"""
import importlib.util
import os
import sys
import tempfile
import tkinter as tk

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)


def load_module():
    path = os.path.join(BASE, 'DiPlay3.6_offline.py')
    spec = importlib.util.spec_from_file_location('diplay36', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FAILS = []


def check(name, ok, detail=''):
    print(('[OK]   ' if ok else '[FAIL] ') + name + (('  ' + detail) if detail else ''))
    if not ok:
        FAILS.append(name)


def main():
    M = load_module()
    root = tk.Tk()
    M.init_scale(root)
    app = M.ADBToolBox(root)
    root.update()

    # ---- 1. FlatRadio 基础行为 ----
    var = tk.StringVar(value='a')
    hits = []
    r1 = M.FlatRadio(root, '甲', var, 'a', on_change=lambda: hits.append('a'))
    r2 = M.FlatRadio(root, '乙', var, 'b', on_change=lambda: hits.append('b'))
    r1.pack()
    r2.pack()
    root.update()
    r2._select()
    root.update()
    check('FlatRadio 点击切换变量', var.get() == 'b', '当前=' + var.get())
    check('FlatRadio 触发回调', hits and hits[-1] == 'b', '回调=' + str(hits))
    r1._select()
    root.update()
    check('FlatRadio 可切回', var.get() == 'a', '当前=' + var.get())

    # ---- 2. 签名来源切换 ----
    app.switch_tab('sign')
    root.update()
    app._on_sign_source_changed()
    root.update()
    check('平台模式：平台单选可见、填写框隐藏',
          bool(app.sign_platform_box.winfo_ismapped())
          and not app.sign_custom_box.winfo_ismapped())

    app._sign_source.set('custom')
    app._on_sign_source_changed()
    root.update()
    check('自定义模式：填写框可见、平台单选隐藏',
          bool(app.sign_custom_box.winfo_ismapped())
          and not app.sign_platform_box.winfo_ismapped())

    # 自定义序列号可写入
    app.sign_custom_var.set('0123ABCD')
    check('自定义序列号读取正确',
          app._sign_serial_value() == '0123ABCD', app._sign_serial_value())

    app._sign_source.set('platform')
    app._on_sign_source_changed()
    root.update()
    check('切回平台模式：序列号取平台固定值',
          app._sign_serial_value() == 'ddb66eefd98476f3',
          app._sign_serial_value())

    # ---- 3. 平台切换 ----
    seen = []
    for pid, pname, serial, _dir in app.SIGN_PLATFORMS:
        app._sign_platform.set(pid)
        app._on_sign_platform_changed()
        root.update()
        got = app._sign_serial_value()
        seen.append((pname, serial, got == serial))
    check('五个平台序列号均正确',
          all(x[2] for x in seen),
          ' '.join('%s=%s' % (x[0], 'OK' if x[2] else 'NG') for x in seen))

    # ---- 4. 固定密钥真实签名 ----
    src = os.path.join(BASE, 'APP', 'wt', 'wt-xbq.apk')
    if not os.path.isfile(src):
        check('测试用 APK 存在', False, src)
    else:
        tmpdir = tempfile.mkdtemp(prefix='diplay36_sign_')
        dst = os.path.join(tmpdir, 'test-signed.apk')
        try:
            ks = os.path.join(BASE, 'keystore', 'wt')
            result = M.apk_sign.resign(src, dst, 'ddb66eefd98476f3',
                                       keystore_dir=ks)
            read_back = M.apk_sign.read_serial(dst)
            check('固定密钥签名产出 APK', os.path.isfile(dst),
                  '大小=%d 字节' % os.path.getsize(dst))
            check('签名包序列号回读正确',
                  read_back.lower().endswith('ddb66eefd98476f3'),
                  read_back)
            check('签名条目数合理', result.get('entries', 0) > 100,
                  'entries=%s' % result.get('entries'))
        except Exception as e:
            check('固定密钥签名产出 APK', False, repr(e))
        finally:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)

    # ---- 5. 自定义签名真实产出（手填序列号 + 即时生成密钥） ----
    if os.path.isfile(src):
        tmpdir = tempfile.mkdtemp(prefix='diplay36_custom_')
        dst = os.path.join(tmpdir, 'custom-signed.apk')
        try:
            app._sign_source.set('custom')
            app._on_sign_source_changed()
            app.sign_custom_var.set('0123abcd')
            app._sign_apk = src
            out = app._do_sign()
            check('自定义签名产出 APK', os.path.isfile(out),
                  '大小=%d 字节' % os.path.getsize(out))
            read_back = M.apk_sign.read_serial(out)
            check('自定义签名序列号回读正确',
                  read_back.lower().endswith('0123abcd'), read_back)
            app._sign_source.set('platform')
            app._on_sign_source_changed()
        except Exception as e:
            check('自定义签名产出 APK', False, repr(e))
        finally:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)

    try:
        root.destroy()
    except Exception:
        pass

    print()
    if FAILS:
        print('签名页回归测试失败 %d 项：%s' % (len(FAILS), ', '.join(FAILS)))
        return 1
    print('签名页回归测试全部通过。')
    return 0


if __name__ == '__main__':
    sys.exit(main())
