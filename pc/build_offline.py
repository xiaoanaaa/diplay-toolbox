# -*- coding: utf-8 -*-
"""
DiPlay 3.6 在线版 Nuitka 原生编译构建脚本

    python build_offline.py --onefile        # 单文件 exe（不含 APK，安装时云端下载）

辅助命令：
    python build_offline.py --check
    python build_offline.py --clean-onefile
    python build_offline.py --no-lto --jobs=1
"""
import argparse
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time


try:
    sys.stdout.reconfigure(errors='replace')
    sys.stderr.reconfigure(errors='replace')
except Exception:
    pass

BASE = os.path.dirname(os.path.abspath(__file__))
os.chdir(BASE)

APP = 'DiPlay3.6_offline.py'
ONEFILE_OUT_DIR = os.environ.get('DIPLAY_OUT_DIR') or 'dist_nuitka_offline_36'
ONEFILE_EXE = os.path.join(ONEFILE_OUT_DIR, 'DiPlay工具箱电脑版v4.1-无线ADB修复版.exe')
ONEFILE_REPORT = os.path.join(ONEFILE_OUT_DIR, 'protection_status.txt')

# 7 个模块 × 5 平台共 35 个 APK 文件名（不含 Auto/高德），安装时按平台匹配。
APK_PLATFORMS = ('wt', 'fy', 'cs75p', 'unit', '55p')
APPS_OFFLINE = ['DiPlay-jyj', 'DiPlay-fxb', 'CarUp',
                'xbq', 'carlink', 'DiPlayStore', 'OpenHC']
APKS = ['%s-%s.apk' % (p, a) for p in APK_PLATFORMS for a in APPS_OFFLINE]


def apk_relpath(name):
    low = name.lower()
    for platform in APK_PLATFORMS:
        if low.startswith(platform + '-'):
            return os.path.join('APP', platform, name)
    raise ValueError('无法判断 APK 平台目录：%s' % name)


APK_PATHS = {name: apk_relpath(name) for name in APKS}
SUPPORT = ['adb.exe', 'AdbWinApi.dll', 'AdbWinUsbApi.dll', 'app.ico']

# 真实应用图标（商店页与功能模块卡片用）
ASSET_ICONS = [os.path.join('assets_icons', n) for n in ('DiPlayStore.png',)]

# 五平台固定签名文件：keystore/<平台>/{private.pk8, cert.pem}
# 目录名与平台 id 的映射：unit -> unit-t
KEYSTORE_DIRS = ('wt', 'fy', 'cs75p', 'unit-t', '55p')
KEYSTORE_FILES = [os.path.join('keystore', d, fn)
                  for d in KEYSTORE_DIRS
                  for fn in ('private.pk8', 'cert.pem')]

DATA_FILES = SUPPORT
# APK 不再随 exe 分发，因此不列入必需文件；工程里保留 APP/ 只为本地核对与云端发布。
REQUIRED = [APP, 'apk_sign.py'] \
    + DATA_FILES + KEYSTORE_FILES + ASSET_ICONS


def human_size(n):
    for unit in ('B', 'KB', 'MB', 'GB'):
        if n < 1024 or unit == 'GB':
            return f'{n:.1f} {unit}'
        n /= 1024


def run(cmd, **kwargs):
    print('> ' + ' '.join(cmd))
    return subprocess.run(cmd, **kwargs)


def nuitka_version():
    try:
        r = subprocess.run(
            [sys.executable, '-m', 'nuitka', '--version'],
            capture_output=True, text=True, timeout=30)
        if r.returncode == 0:
            lines = [ln.strip() for ln in (r.stdout or '').splitlines() if ln.strip()]
            return ' / '.join(lines[:2]) if lines else '已安装'
    except Exception as e:
        return f'不可用：{e}'
    return '不可用'


def nuitka_version_tuple():
    """返回 (major, minor)；取不到时按新版处理。"""
    try:
        r = subprocess.run(
            [sys.executable, '-m', 'nuitka', '--version'],
            capture_output=True, text=True, timeout=60)
        first = (r.stdout or '').strip().splitlines()
        if first:
            parts = first[0].strip().split('.')
            return tuple(int(p) for p in parts[:2] if p.isdigit()) or (2, 0)
    except Exception:
        pass
    return (2, 0)


def console_no_window_flag():
    """Nuitka 2.0 起是 --windows-console-mode，1.9 及更早是 --disable-console。"""
    return ('--windows-console-mode=disable' if nuitka_version_tuple() >= (2, 0)
            else '--disable-console')


def mingw_status():
    local = os.environ.get('LOCALAPPDATA', '')
    gccs = glob.glob(os.path.join(
        local, 'Nuitka', 'Nuitka', 'Cache', 'downloads', 'gcc',
        'x86_64', '*', 'mingw64', 'bin', 'gcc.exe'))
    if gccs:
        return '已就绪：' + gccs[0]
    zips = glob.glob(os.path.join(
        local, 'Nuitka', 'Nuitka', 'Cache', 'downloads', 'gcc',
        'x86_64', '*', 'winlibs-*.zip'))
    if zips:
        return '已下载，首次构建会自动解压：' + zips[0]
    return '未缓存；首次构建会自动下载 MinGW64（约 255MB）'


def check_env():
    print('=' * 62)
    print(' DiPlay 3.6 在线版 · Nuitka 构建环境检查')
    print('=' * 62)
    missing = [f for f in REQUIRED if not os.path.exists(f)]
    for f in REQUIRED:
        mark = 'OK' if os.path.exists(f) else '缺失'
        print(f'[{mark:2s}] {f}')
    print()
    print('Python     :', sys.version.split()[0], f'({sys.executable})')
    print('Nuitka     :', nuitka_version())
    print('MinGW64    :', mingw_status())
    free = shutil.disk_usage(BASE).free
    print('可用磁盘   :', human_size(free))
    print()
    if missing:
        print(f'[错误] 缺少 {len(missing)} 个文件，请补齐后重试。')
        return False
    if free < 2 * 1024 ** 3:
        print('[错误] 磁盘剩余空间不足 2GB，Nuitka 构建可能失败。')
        return False
    print('[OK] 构建环境检查通过。')
    return True


def app_running():
    try:
        r = subprocess.run(
            ['tasklist', '/FI', 'IMAGENAME eq DiPlay工具箱电脑版v-3.6.exe'],
            capture_output=True, text=True, timeout=10,
            encoding='utf-8', errors='replace')
        return 'DiPlay工具箱电脑版v-3.6.exe' in (r.stdout or '')
    except Exception:
        return False


def clean_onefile():
    if app_running():
        print('[错误] 检测到 DiPlay工具箱电脑版v-3.6.exe 仍在运行，无法覆盖单文件输出。')
        print('       请先关闭程序；或在终端执行：taskkill /IM DiPlay工具箱电脑版v-3.6.exe /F')
        return False
    ok = True
    for path in (ONEFILE_OUT_DIR, 'DiPlay3.6_offline.build',
                 'DiPlay3.6_offline.onefile-build',
                 'nuitka-crash-report.xml'):
        if os.path.isdir(path):
            try:
                shutil.rmtree(path)
                print('已删除目录:', path)
            except OSError as e:
                print('[错误] 无法删除目录:', path, e)
                ok = False
        elif os.path.exists(path):
            try:
                os.remove(path)
                print('已删除文件:', path)
            except OSError as e:
                print('[错误] 无法删除文件:', path, e)
                ok = False
    return ok


def build_onefile(args):
    if not check_env():
        return 1
    if not clean_onefile():
        return 1
    os.makedirs(ONEFILE_OUT_DIR, exist_ok=True)

    cmd = [
        sys.executable, '-m', 'nuitka',
        '--onefile',
        # 启用 zstd 压缩：运行时本体从 ~168MB 压到 ~55MB，代价是首次启动
        # 多花约 1 秒解包，之后从临时目录直接跑。
        '--assume-yes-for-downloads',
        # 工程位于中文路径时 ccache 写不了临时统计文件（Permission denied），直接关闭
        '--disable-ccache',
        '--mingw64',
        '--enable-plugins=tk-inter',
        '--disable-plugins=implicit-imports',
        '--include-package=PIL',
        '--include-module=apk_sign',
        console_no_window_flag(),
        '--windows-icon-from-ico=app.ico',
        '--company-name=XiaoAn',
        '--product-name=DiPlay Toolbox',
        '--file-version=4.1.0.0',
        '--product-version=4.1.0.0',
        '--file-description=DiPlay Toolbox',
        '--copyright=Copyright (C) 2026 XiaoAn',
        '--python-flag=no_docstrings',
        '--output-dir=' + ONEFILE_OUT_DIR,
        '--output-filename=' + os.path.basename(ONEFILE_EXE),
        '--remove-output',
    ]
    cmd.append('--lto=no' if args.no_lto else '--lto=yes')
    if getattr(args, 'jobs', 0) and args.jobs > 0:
        cmd.append('--jobs=%d' % args.jobs)
    for name in SUPPORT:
        cmd.append(f'--include-data-files={name}={name}')
    # keystore 用目录方式整包带入，保留 wt/fy/cs75p/unit-t/55p 子目录结构
    cmd.append('--include-data-dir=keystore=keystore')
    # 真实应用图标
    cmd.append('--include-data-dir=assets_icons=assets_icons')
    cmd.append(APP)

    print()
    print('开始 Nuitka 单文件原生编译（不含内置 APK）…')
    started = time.time()
    r = run(cmd)
    elapsed = time.time() - started
    if r.returncode != 0:
        print(f'[错误] Nuitka 单文件构建失败，退出码 {r.returncode}，耗时 {elapsed:.1f}s。')
        return 2
    if not os.path.exists(ONEFILE_EXE):
        print('[错误] 未生成单文件发布程序:', ONEFILE_EXE)
        return 2

    print(f'[OK] 程序主体构建完成，耗时 {elapsed:.1f}s')
    print('本地版：APK 由用户自行选择，不内置、不联网。')

    size_mb = os.path.getsize(ONEFILE_EXE) / (1024 * 1024)
    print('单文件大小: %.1f MB' % size_mb)

    # 体积护栏：应远小于 150MB；超标说明误带了资源。
    if size_mb > 150:
        print(f'[警告] 单文件超过 150MB（{size_mb:.1f} MB），请检查是否误带资源。')

    for report in (ONEFILE_REPORT,):
        try:
            os.remove(report)
        except OSError:
            pass

    exe_abs = os.path.abspath(ONEFILE_EXE)
    print()
    print('正在验证加固状态…')
    try:
        v = subprocess.run([exe_abs, '--verify-protection'],
                           cwd=ONEFILE_OUT_DIR, timeout=300)
        print('--verify-protection 退出码:', v.returncode)
    except Exception as e:
        print('[警告] 验证程序运行失败:', e)
        return 3
    if v.returncode != 0:
        print('[警告] 未识别为 Nuitka 原生编译，请检查构建输出。')
        return 3

    try:
        subprocess.run([exe_abs, '--version'],
                       cwd=ONEFILE_OUT_DIR, timeout=300)
    except Exception:
        pass

    for report in (ONEFILE_REPORT, ONEFILE_PACK_REPORT):
        try:
            os.remove(report)
        except OSError:
            pass

    print()
    print('=' * 62)
    print(' 单文件加固版构建完成')
    print(' 分发时只需复制这一个文件：')
    print(' ' + os.path.abspath(ONEFILE_EXE))
    print(' 体积 %.1f MB；本地安装版，不联网。' % size_mb)
    print('=' * 62)
    return 0


def main():
    parser = argparse.ArgumentParser(description='DiPlay 电脑版工具箱 Nuitka 原生编译构建')
    parser.add_argument('--check', action='store_true', help='只检查环境')
    parser.add_argument('--onefile', action='store_true',
                        help='单文件 exe（不含 APK）')
    parser.add_argument('--clean-onefile', action='store_true', help='清理单文件构建产物')
    parser.add_argument('--no-lto', action='store_true', help='关闭 LTO，加快构建/排错')
    parser.add_argument('--jobs', type=int, default=0,
                        help='并行编译任务数；0=自动，1=串行（可避开 gcc 卡死）')
    args = parser.parse_args()

    if args.check:
        return 0 if check_env() else 1
    if args.clean_onefile:
        if not clean_onefile():
            return 1
        print('[OK] 已清理单文件构建产物。')
        return 0
    if args.onefile:
        return build_onefile(args)
    parser.print_help()
    print('用法：python build_offline.py --onefile')
    return 1


if __name__ == '__main__':
    sys.exit(main())
