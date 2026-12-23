# -*- coding: utf-8 -*-
"""
DiPlay 安装工具箱 v4.1
界面：浅色冰蓝工作台（纯 tkinter + Pillow 自绘，无第三方 UI 框架依赖）
说明：单文件版，安装包不内置，安装时按平台从云端下载；云端商店与授权联网使用。不包含 Auto 导航模块。
"""
import tkinter as tk
from tkinter import messagebox
from tkinter import filedialog
from tkinter import font as tkfont
import subprocess
import threading
import os
import sys
import socket
import time
import hmac
import hashlib
import uuid
import platform
import queue
import re
import math
import shutil
import tempfile
import unicodedata
import webbrowser
import zipfile
from datetime import datetime, date, timedelta
import json

from PIL import Image, ImageDraw, ImageFilter, ImageOps, ImageTk

import apk_pack
import apk_sign
import cloud_apk
import cloud_remote

try:
    RESAMPLE = Image.Resampling.LANCZOS
    RESAMPLE_FAST = Image.Resampling.BILINEAR
except AttributeError:  # 兼容旧版 Pillow
    RESAMPLE = Image.LANCZOS
    RESAMPLE_FAST = Image.BILINEAR

try:
    import ctypes
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
except Exception:
    ctypes = None

CREATE_NO_WINDOW = 0x08000000 if os.name == 'nt' else 0
LICENSE_SITE = ''
LICENSE_URL = ''
SITE_URL = ''

# 全局字号放大系数（2026-12-09 用户反馈「所有字体太小」，
# 随后又反馈「太大了，只调大一滴滴」→ 收到 1.06）
FONT_SCALE = 1.06

# 中文排版禁则：这些字符不能出现在行首 / 行尾
NO_LINE_START = '。，、；：？！）」』】》〉”’·%…'
NO_LINE_END = '（「『【《〈“‘#$@'


def is_word_char(ch):
    """是否属于英文单词字符（避免把 APK / DiPlay 从中间截断）。"""
    return ch.isascii() and (ch.isalnum() or ch in '.-_')

# ============================ 主题与绘制工具 ============================
THEME = {
    'bg_top': '#F7FBFF',
    'bg_bottom': '#E9F1FC',
    'card': '#FFFFFF',
    'card_border': '#E1EAF6',
    'inner': '#F8FBFF',
    'inner_border': '#E3ECF8',
    'text': '#20304A',
    'muted': '#64758B',
    'dim': '#93A3B8',
    'accent': '#2F6FED',
    'accent2': '#22B8D9',
    'success': '#0E9F6E',
    'warn': '#B7791F',
    'danger': '#D94A55',
    'line': '#E7EEF8',
}

_SCALE = None


def workarea(win):
    """Windows 工作区（排除任务栏）；失败时回退到整个屏幕。"""
    try:
        if sys.platform == 'win32' and ctypes is not None:
            class RECT(ctypes.Structure):
                _fields_ = [('left', ctypes.c_long), ('top', ctypes.c_long),
                            ('right', ctypes.c_long), ('bottom', ctypes.c_long)]

            rect = RECT()
            ok = ctypes.windll.user32.SystemParametersInfoW(
                0x0030, 0, ctypes.byref(rect), 0)  # SPI_GETWORKAREA
            if ok and rect.right > rect.left and rect.bottom > rect.top:
                return (rect.left, rect.top,
                        rect.right - rect.left, rect.bottom - rect.top)
    except Exception:
        pass
    try:
        return (0, 0, win.winfo_screenwidth(), win.winfo_screenheight())
    except Exception:
        return (0, 0, 1920, 1080)


def _ui_scale_path():
    try:
        base = os.environ.get('APPDATA') or os.path.expanduser('~')
        folder = os.path.join(base, 'DiPlayToolbox')
        if not os.path.isdir(folder):
            os.makedirs(folder, exist_ok=True)
        return os.path.join(folder, 'ui_scale.txt')
    except Exception:
        return ''


def read_ui_scale_override():
    """用户在界面里设过的缩放比例（None=自动适应屏幕）。"""
    try:
        path = _ui_scale_path()
        if path and os.path.isfile(path):
            with open(path, 'r', encoding='utf-8') as f:
                value = float(f.read().strip())
            if 0.6 <= value <= 1.6:
                return round(value, 2)
    except Exception:
        pass
    return None


def save_ui_scale_override(value):
    try:
        path = _ui_scale_path()
        if not path:
            return False
        with open(path, 'w', encoding='utf-8') as f:
            f.write('%.2f' % value)
        return True
    except Exception:
        return False


def dpi_scale_for(root, base_w, base_h):
    """按工作区自适应：小屏也完整显示，不再被任务栏/屏幕边缘裁掉。"""
    try:
        dpi = root.winfo_fpixels('1i')
    except Exception:
        dpi = 96.0
    _left, _top, aw, ah = workarea(root)
    # 0.92/0.96 留出标题栏与边缘余量；0.60 下限保证小屏仍能完整显示
    fit = min(aw * 0.96 / base_w, ah * 0.92 / base_h)
    s = min(dpi / 96.0, fit)
    return round(max(0.60, min(1.60, s)), 2)


def init_scale(root):
    global _SCALE
    if _SCALE is None:
        _SCALE = read_ui_scale_override() or dpi_scale_for(root, 1024, 800)
    return _SCALE


def S(v):
    return int(round(v * (_SCALE or 1.0)))


def F(pt, bold=False, family='微软雅黑'):
    """字号换算。

    FONT_SCALE 是全局放大系数（2026-12-09 用户要求「所有字体太小」）：
    统一乘一次，避免逐处改 pt 数值导致遗漏或改动过大。
    """
    weight = 'bold' if bold else 'normal'
    px = pt * 96 / 72 * (_SCALE or 1.0) * FONT_SCALE
    return (family, -max(8, int(round(px))), weight)


def F0(pt, bold=False, family='微软雅黑'):
    """不放大字号的换算（功能模块入口卡片保持原大小用）。"""
    weight = 'bold' if bold else 'normal'
    px = pt * 96 / 72 * (_SCALE or 1.0)
    return (family, -max(8, int(round(px))), weight)


def hex_rgb(c):
    c = c.lstrip('#')
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def gradient_image(w, h, top, bottom):
    try:
        grad = Image.linear_gradient('L').resize((max(1, w), max(1, h)), RESAMPLE_FAST)
    except AttributeError:
        grad = Image.new('L', (1, 256))
        for y in range(256):
            grad.putpixel((0, y), y)
        grad = grad.resize((max(1, w), max(1, h)), RESAMPLE_FAST)
    return ImageOps.colorize(grad, top, bottom).convert('RGBA')


def rounded_image(w, h, r, fill=None, top=None, bottom=None, border=None, bw=1, ss=3):
    """超采样圆角矩形 / 渐变矩形，边缘平滑"""
    w, h = max(1, int(w)), max(1, int(h))
    r = max(0, int(r))
    W, H = w * ss, h * ss
    rp = max(0, r * ss)
    bwp = max(0, int(bw * ss))
    radius = min(rp, min(W, H) // 2)

    outer = Image.new('L', (W, H), 0)
    ImageDraw.Draw(outer).rounded_rectangle([0, 0, W - 1, H - 1], radius=radius, fill=255)

    if top and bottom:
        fill_img = gradient_image(W, H, top, bottom)
    else:
        fill_img = Image.new('RGBA', (W, H), hex_rgb(fill or '#000000') + (255,))

    base = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    if border and bwp > 0:
        base.paste(Image.new('RGBA', (W, H), hex_rgb(border) + (255,)), (0, 0), outer)
        inner = Image.new('L', (W, H), 0)
        ImageDraw.Draw(inner).rounded_rectangle(
            [bwp, bwp, W - 1 - bwp, H - 1 - bwp],
            radius=max(0, radius - bwp), fill=255)
        base.paste(fill_img, (0, 0), inner)
    else:
        base.paste(fill_img, (0, 0), outer)
    return base.resize((w, h), RESAMPLE)


def glow_image(size, color, alpha=110):
    img = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    pad = size * 0.18
    ImageDraw.Draw(img).ellipse([pad, pad, size - pad, size - pad],
                                fill=hex_rgb(color) + (alpha,))
    img = img.filter(ImageFilter.GaussianBlur(max(1, size * 0.16)))
    return img


def make_background(w, h):
    base = gradient_image(w, h, THEME['bg_top'], THEME['bg_bottom'])
    layer = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.ellipse([-w * 0.28, -h * 0.38, w * 0.54, h * 0.46], fill=(84, 142, 255, 24))
    d.ellipse([w * 0.55, h * 0.02, w * 1.18, h * 0.78], fill=(52, 205, 230, 16))
    d.ellipse([-w * 0.22, h * 0.52, w * 0.52, h * 1.3], fill=(120, 160, 255, 14))
    layer = layer.filter(ImageFilter.GaussianBlur(int(max(10, w * 0.085))))
    base = Image.alpha_composite(base, layer)
    return base.convert('RGB')


def shadow_image(w, h, r, blur=10, alpha=52):
    """白色卡片下方的柔和投影"""
    pad = max(6, int(blur * 1.4))
    img = Image.new('RGBA', (w + pad * 2, h + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([pad, pad + 3, pad + w - 1, pad + h + 2],
                        radius=r, fill=(120, 148, 184, alpha))
    img = img.filter(ImageFilter.GaussianBlur(blur))
    return img


def paste_card(canvas, ui, x, y, w, h, r, fill=None, border=None):
    """带投影的卡片"""
    pad = max(6, int(S(10) * 1.4))
    sw, sh = S(w) + pad * 2, S(h) + pad * 2
    shadow = shadow_image(S(w), S(h), S(r), blur=max(4, S(10)), alpha=58)
    canvas.create_image(S(x) - pad, S(y) - pad, anchor='nw', image=ui.photo(shadow))
    img = rounded_image(S(w), S(h), S(r), fill=fill or THEME['card'],
                        border=border or THEME['card_border'], bw=max(1, S(1)))
    return canvas.create_image(S(x), S(y), anchor='nw', image=ui.photo(img))


# ---------------------------- 线性图标 ----------------------------
_ICON_CACHE = {}


def icon_image(name, size, color):
    key = (name, int(size), color)
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    SZ = max(16, int(size) * 4)
    img = Image.new('RGBA', (SZ, SZ), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    u = SZ / 24.0
    c = hex_rgb(color) + (255,)
    lw = max(1, int(round(SZ * 0.082)))

    def sc(*vals):
        return [v * u for v in vals]

    if name == 'display':
        d.rounded_rectangle(sc(2.5, 4, 21.5, 17), radius=2.2 * u, outline=c, width=lw)
        d.line(sc(12, 17.2, 12, 21), fill=c, width=lw)
        d.line(sc(8, 21, 16, 21), fill=c, width=lw)
        d.polygon([(10.1 * u, 7.6 * u), (10.1 * u, 13.4 * u), (15.4 * u, 10.5 * u)], fill=c)

    elif name == 'phone':
        d.rounded_rectangle(sc(4.2, 3, 13.2, 21), radius=2.0 * u, outline=c, width=lw)
        d.ellipse(sc(7.8, 17.4, 9.6, 19.2), fill=c)
        d.ellipse(sc(15.6, 9.7, 17.0, 11.1), fill=c)
        d.arc(sc(14.6, 6.2, 21.4, 13.0), start=-60, end=60, fill=c, width=lw)
        d.arc(sc(11.8, 3.4, 23.8, 15.4), start=-60, end=60, fill=c, width=lw)

    elif name == 'ball':
        d.ellipse(sc(4.5, 4.5, 19.5, 19.5), outline=c, width=lw)
        d.ellipse(sc(9.4, 9.4, 14.6, 14.6), fill=c)
        d.arc(sc(6.2, 2.4, 17.8, 14.0), start=200, end=300, fill=c, width=max(1, lw - 1))

    elif name == 'gauge':
        d.arc(sc(3.8, 5.6, 20.2, 22.2), start=180, end=360, fill=c, width=lw)
        d.line(sc(12, 13.6, 16.6, 8.9), fill=c, width=lw)
        d.ellipse(sc(10.7, 12.3, 13.3, 14.9), fill=c)

    elif name == 'refresh':
        start, end = 305, 220
        d.arc(sc(4.2, 4.2, 19.8, 19.8), start=start, end=end, fill=c, width=lw)
        a = math.radians(start)
        px, py = 12 + 7.8 * math.cos(a), 12 + 7.8 * math.sin(a)
        tx, ty = -math.sin(a), math.cos(a)
        nx, ny = -ty, tx
        tip = (px + tx * 3.2, py + ty * 3.2)
        b1 = (px - tx * 0.6 + nx * 2.6, py - ty * 0.6 + ny * 2.6)
        b2 = (px - tx * 0.6 - nx * 2.6, py - ty * 0.6 - ny * 2.6)
        d.polygon([(tip[0] * u, tip[1] * u), (b1[0] * u, b1[1] * u), (b2[0] * u, b2[1] * u)], fill=c)

    elif name == 'chevron':
        d.line(sc(7.5, 10, 12, 14.5, 16.5, 10), fill=c, width=lw, joint='curve')

    elif name == 'chevron_up':
        d.line(sc(7.5, 14, 12, 9.5, 16.5, 14), fill=c, width=lw, joint='curve')

    elif name == 'download':
        d.line(sc(12, 4, 12, 15.4), fill=c, width=lw)
        d.line(sc(6.8, 10.4, 12, 15.6, 17.2, 10.4), fill=c, width=lw, joint='curve')
        d.line(sc(5.5, 19.6, 18.5, 19.6), fill=c, width=lw)

    elif name == 'play':
        d.polygon([(8.2 * u, 5.0 * u), (18.8 * u, 12.0 * u), (8.2 * u, 19.0 * u)], fill=c)

    elif name == 'arrow_right':
        d.line(sc(4, 12, 19.2, 12), fill=c, width=lw)
        d.line(sc(13.4, 6.2, 19.4, 12, 13.4, 17.8), fill=c, width=lw, joint='curve')

    elif name == 'heart':
        pts = []
        for i in range(72):
            t = 2 * math.pi * i / 72
            x = 16 * math.sin(t) ** 3
            y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
            pts.append(((12 + x * 0.44) * u, (11 - y * 0.44) * u))
        d.polygon(pts, fill=c)

    elif name == 'copy':
        d.rounded_rectangle(sc(8.2, 8.2, 19.8, 19.8), radius=1.8 * u, outline=c, width=lw)
        d.line(sc(5.4, 15.6, 4.2, 15.6, 4.2, 4.2, 15.6, 4.2, 15.6, 5.4), fill=c, width=lw)

    elif name == 'shield':
        d.line(sc(12, 2.8, 19.4, 5.6, 19.4, 11.2, 12, 21.2, 4.6, 11.2, 4.6, 5.6, 12, 2.8),
               fill=c, width=lw, joint='curve')
        d.line(sc(8.4, 11.6, 11.2, 14.4, 15.8, 8.6), fill=c, width=lw, joint='curve')

    elif name == 'key':
        d.ellipse(sc(3.6, 8.8, 11.8, 17.0), outline=c, width=lw)
        d.line(sc(10.6, 12.9, 21.2, 12.9), fill=c, width=lw)
        d.line(sc(17.0, 12.9, 17.0, 17.0), fill=c, width=lw)
        d.line(sc(20.2, 12.9, 20.2, 16.0), fill=c, width=lw)

    elif name == 'close':
        d.line(sc(6.4, 6.4, 17.6, 17.6), fill=c, width=lw)
        d.line(sc(17.6, 6.4, 6.4, 17.6), fill=c, width=lw)

    elif name == 'check':
        d.line(sc(5.2, 12.6, 10.0, 17.2, 18.8, 7.2), fill=c, width=lw, joint='curve')

    elif name == 'info':
        d.ellipse(sc(3.6, 3.6, 20.4, 20.4), outline=c, width=lw)
        d.ellipse(sc(10.9, 6.6, 13.1, 8.8), fill=c)
        d.line(sc(12, 10.6, 12, 17.2), fill=c, width=lw)

    elif name == 'star':
        d.polygon([(12 * u, 2.6 * u), (14.3 * u, 9.7 * u), (21.4 * u, 12 * u),
                   (14.3 * u, 14.3 * u), (12 * u, 21.4 * u), (9.7 * u, 14.3 * u),
                   (2.6 * u, 12 * u), (9.7 * u, 9.7 * u)], fill=c)

    elif name == 'nav':
        d.polygon([(12 * u, 2.8 * u), (21 * u, 21 * u), (12 * u, 16.6 * u),
                   (3 * u, 21 * u)], fill=c)

    elif name == 'music':
        d.ellipse(sc(3.6, 15.8, 9.9, 21.3), fill=c)
        d.ellipse(sc(13.9, 13.8, 20.2, 19.3), fill=c)
        d.line(sc(9.6, 18.6, 9.6, 5.4), fill=c, width=lw)
        d.line(sc(19.9, 16.6, 19.9, 3.4), fill=c, width=lw)
        d.polygon(sc(9.6, 5.4, 19.9, 3.4, 19.9, 7.0, 9.6, 9.0), fill=c)

    elif name == 'shop':
        d.rounded_rectangle(sc(3.6, 4.2, 20.4, 10.0), radius=1.4 * u, outline=c, width=lw)
        d.line(sc(4.7, 10.0, 4.7, 20.6, 19.3, 20.6, 19.3, 10.0), fill=c, width=lw, joint='curve')
        d.rounded_rectangle(sc(9.4, 13.9, 14.6, 20.6), radius=1.0 * u, outline=c, width=lw)

    elif name == 'terminal':
        d.rounded_rectangle(sc(2.8, 4.2, 21.2, 19.8), radius=2.0 * u, outline=c, width=lw)
        d.line(sc(6.6, 9.4, 10.6, 12.4, 6.6, 15.4), fill=c, width=lw, joint='curve')
        d.line(sc(12.6, 15.8, 17.8, 15.8), fill=c, width=lw)

    elif name == 'car':
        d.rounded_rectangle(sc(3.2, 9.4, 20.8, 17.4), radius=2.0 * u, outline=c, width=lw)
        d.line(sc(6.4, 9.4, 8.6, 5.6, 15.4, 5.6, 17.6, 9.4), fill=c, width=lw, joint='curve')
        d.ellipse(sc(6.6, 16.4, 9.8, 19.6), fill=c)
        d.ellipse(sc(14.2, 16.4, 17.4, 19.6), fill=c)

    elif name == 'wifi':
        d.arc(sc(3.0, 4.4, 21.0, 22.4), start=200, end=340, fill=c, width=lw)
        d.arc(sc(6.4, 8.0, 17.6, 19.2), start=200, end=340, fill=c, width=lw)
        d.ellipse(sc(10.4, 15.4, 13.6, 18.6), fill=c)

    elif name == 'tag':
        d.rounded_rectangle(sc(3.4, 3.4, 20.6, 20.6), radius=2.4 * u, outline=c, width=lw)
        d.ellipse(sc(7.0, 7.0, 10.4, 10.4), fill=c)
        d.line(sc(11.6, 11.6, 17.0, 17.0), fill=c, width=lw)

    else:
        d.ellipse(sc(6, 6, 18, 18), outline=c, width=lw)

    img = img.resize((max(1, int(size)), max(1, int(size))), RESAMPLE)
    _ICON_CACHE[key] = img
    return img


def paste_round(canvas, ui, x, y, w, h, r, fill=None, border=None, top=None, bottom=None, bw=1):
    img = rounded_image(S(w), S(h), S(r), fill=fill, top=top, bottom=bottom,
                        border=border, bw=max(1, S(bw)) if border else 0)
    return canvas.create_image(S(x), S(y), anchor='nw', image=ui.photo(img))


def draw_text(canvas, x, y, text, pt, color, bold=False, anchor='nw', family='微软雅黑', width=None):
    kw = dict(text=text, anchor=anchor, fill=color, font=F(pt, bold, family))
    if width:
        kw['width'] = S(width)
    return canvas.create_text(S(x), S(y), **kw)


def put_icon(canvas, ui, cx, cy, size, name, color):
    ph = ui.icon(name, S(size), color)
    return canvas.create_image(S(cx), S(cy), anchor='center', image=ph)


def app_icon_photo(ui, base_dir, box_px):
    """读取 app.ico，裁掉白边后等比缩放到指定方框内"""
    try:
        img = Image.open(os.path.join(base_dir, 'app.ico')).convert('RGBA')
        gray = img.convert('L')
        mask = gray.point(lambda v: 255 if v < 245 else 0)
        bbox = mask.getbbox()
        if bbox:
            pad = max(2, int((bbox[2] - bbox[0]) * 0.04))
            bbox = (max(0, bbox[0] - pad), max(0, bbox[1] - pad),
                    min(img.width, bbox[2] + pad), min(img.height, bbox[3] + pad))
            img = img.crop(bbox)
        w, h = img.size
        scale = min(box_px / max(1, w), box_px / max(1, h))
        nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
        img = img.resize((nw, nh), RESAMPLE)
        return ui.photo(img), nw, nh
    except Exception:
        return None, 0, 0


def draw_app_logo(canvas, ui, base_dir, x, y, size, radius):
    """白底圆角图标牌，内部使用 app.ico"""
    paste_round(canvas, ui, x, y, size, size, radius,
                fill='#FFFFFF', border='#DCE7F5')
    photo, iw, ih = app_icon_photo(ui, base_dir, S(size - 8))
    if photo is not None:
        canvas.create_image(S(x + size / 2), S(y + size / 2),
                            anchor='center', image=photo)
    else:
        paste_round(canvas, ui, x, y, size, size, radius,
                    top='#5B93FF', bottom='#2F63E8')
        draw_text(canvas, x + size / 2, y + size / 2, 'D',
                  size * 0.38, '#FFFFFF', bold=True, anchor='center')


def center_window(win, w, h):
    try:
        left, top, sw, sh = workarea(win)
        x = max(left, left + (sw - w) // 2)
        y = max(top, top + (sh - h) // 2 - S(8))
        win.geometry(f"{w}x{h}+{x}+{y}")
    except Exception:
        win.geometry(f"{w}x{h}")


def set_window_icon(win, base_dir):
    try:
        icon_path = os.path.join(base_dir, 'app.ico')
        if os.path.exists(icon_path):
            win.iconbitmap(icon_path)
    except Exception:
        pass


def get_base_dir():
    """资源根目录。

    单文件版运行时 __file__ 位于自解压临时目录，adb.exe、DLL、图标、
    donate.png 都在该目录内；必须始终以它为准。
    不能再因为 exe 旁边恰好有 adb.exe 就改用 exe 目录，否则会误判
    “缺少 AdbWinApi.dll / AdbWinUsbApi.dll / app.ico”。
    """
    return os.path.abspath(os.path.dirname(__file__))


APK_PLATFORMS = ('wt', 'fy', 'cs75p', 'unit', '55p')


def apk_platform(apk_name):
    low = str(apk_name or '').lower()
    for platform in APK_PLATFORMS:
        if low.startswith(platform + '-'):
            return platform
    return ''


def find_local_apk(base_dir, apk_name):
    """按 根目录 → APP/<平台> → APP/* 的顺序查找本地 APK。"""
    name = str(apk_name or '')
    if not name or os.path.basename(name) != name:
        return ''
    candidates = [os.path.join(base_dir, name)]
    platform = apk_platform(name)
    if platform:
        candidates.append(os.path.join(base_dir, 'APP', platform, name))
    for path in candidates:
        if os.path.isfile(path):
            return path

    app_dir = os.path.join(base_dir, 'APP')
    try:
        for entry in os.scandir(app_dir):
            if not entry.is_dir():
                continue
            path = os.path.join(entry.path, name)
            if os.path.isfile(path):
                return path
    except OSError:
        pass
    return ''


# ============================ APK 清单解析（不依赖 aapt） ============================
# 手机版工具箱能显示 APK 的包名与版本，电脑端同样要能读出来，
# 否则直装之后没法给出「装的是什么」，也无法用 monkey 启动。
# 这里直接解析 APK 内二进制 AndroidManifest.xml（AXML）的字符串池与
# manifest 元素的属性，不依赖 aapt / aapt2，也不需要连车机。
_AXML_STRING_POOL = 0x0001
_AXML_START_ELEMENT = 0x0102
_AXML_TYPE_STRING = 0x03
_AXML_TYPE_INT_DEC = 0x10
_AXML_TYPE_INT_HEX = 0x11


def _u32(data, off):
    return int.from_bytes(data[off:off + 4], 'little')


def _u16(data, off):
    return int.from_bytes(data[off:off + 2], 'little')


def _axml_string_pool(data, off):
    """解析字符串池 chunk，返回 (字符串列表, 字符串池结束后的偏移)。

    ResStringPool_header：stringCount(+8) styleCount(+12) flags(+16)
    stringsStart(+20) stylesStart(+24)，偏移数组从 +28 开始。
    """
    string_count = _u32(data, off + 8)
    flags = _u32(data, off + 16)
    strings_start = _u32(data, off + 20)
    is_utf8 = bool(flags & (1 << 8))
    base = off + strings_start
    strings = []
    for i in range(string_count):
        pos = base + _u32(data, off + 28 + i * 4)
        if is_utf8:
            # UTF-8：两个变长长度（字符数、字节数），按字节数截取
            byte_len = data[pos + 1]
            if byte_len & 0x80:
                byte_len = ((byte_len & 0x7F) << 8) | data[pos + 2]
                pos += 3
            else:
                pos += 2
            strings.append(data[pos:pos + byte_len].decode('utf-8', 'replace'))
        else:
            length = _u16(data, pos)
            pos += 2
            if length & 0x8000:
                length = ((length & 0x7FFF) << 16) | _u16(data, pos)
                pos += 2
            strings.append(data[pos:pos + length * 2].decode('utf-16-le', 'replace'))
    return strings, off + _u32(data, off + 4)


def parse_apk_manifest(apk_path):
    """读取 APK 的包名、版本名与 versionCode。

    返回 (package, version_name, version_code)；解析失败返回 ('', '', '')。
    """
    try:
        with zipfile.ZipFile(apk_path) as zf:
            data = zf.read('AndroidManifest.xml')
    except Exception:
        return '', '', ''

    strings = []
    package = version_name = version_code = ''
    off = 8  # 跳过文件头（RES_XML_TYPE）
    try:
        while off + 8 <= len(data):
            ctype = _u16(data, off)
            chunk_size = _u32(data, off + 4)
            if chunk_size <= 0:
                break
            if ctype == _AXML_STRING_POOL:
                strings, _ = _axml_string_pool(data, off)
            elif ctype == _AXML_START_ELEMENT and strings:
                name_idx = _u32(data, off + 20)
                attr_start = _u16(data, off + 24)
                attr_size = _u16(data, off + 26)
                attr_count = _u16(data, off + 28)
                elem = strings[name_idx] if name_idx < len(strings) else ''
                if elem == 'manifest':
                    for i in range(attr_count):
                        a = off + 16 + attr_start + i * attr_size
                        attr_name = strings[_u32(data, a + 4)] \
                            if _u32(data, a + 4) < len(strings) else ''
                        data_type = data[a + 15]
                        if data_type == _AXML_TYPE_STRING:
                            value = strings[_u32(data, a + 16)] \
                                if _u32(data, a + 16) < len(strings) else ''
                        elif data_type == _AXML_TYPE_INT_DEC:
                            value = str(_u32(data, a + 16))
                        elif data_type == _AXML_TYPE_INT_HEX:
                            value = hex(_u32(data, a + 16))
                        else:
                            value = ''
                        if attr_name == 'package':
                            package = value
                        elif attr_name == 'versionName':
                            version_name = value
                        elif attr_name == 'versionCode':
                            version_code = value
            off += chunk_size
    except Exception:
        pass
    return package, version_name, version_code


# ============================ 加固/构建状态 ============================
def build_info():
    """返回 (构建类型, 说明, 是否已加固)。"""
    if '__compiled__' in globals():
        return 'nuitka', 'Nuitka 原生编译（无 Python 字节码）', True
    if getattr(sys, 'frozen', False):
        if 'pyarmor_runtime' in sys.modules:
            return 'pyarmor', 'PyArmor 字节码保护已启用', True
        return 'pyinstaller', 'PyInstaller 打包（字节码仍可能被提取）', False
    return 'source', '源码运行（开发模式）', False


def _report_base():
    if '__compiled__' in globals():
        base = os.path.dirname(os.path.abspath(sys.argv[0]))
    elif getattr(sys, 'frozen', False):
        base = os.path.dirname(sys.executable)
    else:
        base = os.path.abspath(os.path.dirname(__file__))
    return base


def _write_status(filename, text):
    try:
        path = os.path.join(_report_base(), filename)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        return path
    except Exception:
        return ''


def write_protection_report(text):
    return _write_status('protection_status.txt', text)


def write_apk_pack_report(text):
    return _write_status('apk_pack_status.txt', text)


def write_cloud_report(text):
    return _write_status('cloud_status.txt', text)


def _cloud_cli(argv):
    # 纯离线版：只校验内置清单，不提供远程清单拉取入口。
    if '--verify-cloud-manifest' not in argv:
        return None
    try:
        manifest = cloud_apk.load_manifest(get_base_dir())
        source = 'embedded'
    except Exception as e:
        msg = '云端清单校验失败：%s' % e
        try:
            print(msg)
        except Exception:
            pass
        write_cloud_report(msg + os.linesep)
        return 4
    if not manifest:
        msg = '未找到云端清单 cloud_manifest.json'
        try:
            print(msg)
        except Exception:
            pass
        write_cloud_report(msg + os.linesep)
        return 3

    names = sorted(manifest['files'])
    lines = [
        'source=' + source,
        'base_url=' + manifest['base_url'],
        'apk_count=%d' % len(names),
    ] + names
    text = os.linesep.join(lines) + os.linesep
    try:
        print(text)
    except Exception:
        pass
    write_cloud_report(text)
    return 0


def _pack_cli(argv):
    pack_arg = None
    for a in argv:
        low = a.lower()
        if (low == '--apk-pack-info' or low == '--verify-apk-pack'
                or low.startswith('--verify-apk-pack=')):
            pack_arg = a
            break
    if not pack_arg:
        return None

    exe = apk_pack.find_pack_exe()
    if not exe:
        msg = '未内置 APK 资源包（本版安装包按车型从云端下载，属正常）'
        try:
            print(msg)
        except Exception:
            pass
        write_apk_pack_report(msg + os.linesep)
        return 3
    try:
        index = apk_pack.read_index(exe)
    except Exception as e:
        msg = '资源包读取失败：%s' % e
        try:
            print(msg)
        except Exception:
            pass
        write_apk_pack_report(msg + os.linesep)
        return 4

    if pack_arg.lower() == '--apk-pack-info':
        lines = [f'资源包：{exe}', f'APK 数量：{len(index["files"])}']
        for name in sorted(index['files']):
            entry = index['files'][name]
            lines.append(f'{name}\t{entry["size"]}')
        text = os.linesep.join(lines) + os.linesep
        try:
            print(text)
        except Exception:
            pass
        write_apk_pack_report(text)
        return 0

    target = pack_arg.split('=', 1)[1].strip() if '=' in pack_arg else ''
    names = [target] if target else sorted(index['files'])
    lines = [f'资源包：{exe}']
    all_ok = True
    for name in names:
        try:
            apk_pack.verify_apk(exe, name, index)
            lines.append(f'[OK] {name}')
            try:
                print('[OK]', name)
            except Exception:
                pass
        except Exception as e:
            all_ok = False
            lines.append(f'[FAIL] {name}: {e}')
            try:
                print('[FAIL]', name, e)
            except Exception:
                pass
    write_apk_pack_report(os.linesep.join(lines) + os.linesep)
    return 0 if all_ok else 1


def _r2_cli(argv):
    """在打包版里实测云端线路：APK 与授权名单均为 R2 优先 + OSS 兜底。

    用法：DiPlay工具箱电脑版v-3.6.exe --verify-cloud-sources
    """
    if '--verify-cloud-sources' not in argv:
        return None
    lines = []

    def out(msg):
        lines.append(msg)
        try:
            print(msg)
        except Exception:
            pass

    try:
        payload = cloud_remote.fetch_remote_manifest(timeout=25)
    except Exception as e:
        out('FAIL 清单拉取失败：%s' % e)
        write_cloud_report(os.linesep.join(lines) + os.linesep)
        return 4

    manifest = cloud_apk.use_r2_source(cloud_apk.normalize_manifest(payload))
    out('清单 base_url（线上） = %s' % payload.get('base_url'))
    out('下载主源            = %s' % manifest['base_url'])
    out('兜底源              = %s' % manifest['alt_base_url'])
    out('APK 数量            = %d' % len(manifest['files']))

    # 授权名单也走云端：R2 主源 + OSS 兜底，同一份签名名单
    out('授权名单主源        = %s' % cloud_remote.LICENSE_URL)
    out('授权名单兜底        = %s' % cloud_remote.OSS_LICENSE_URL)

    name = sorted(manifest['files'])[0]
    entry = manifest['files'][name]
    tmp_dir = tempfile.mkdtemp(prefix='diplay_verify_')
    dest = os.path.join(tmp_dir, name)
    try:
        cloud_apk.download_apk(manifest, name, dest,
                               progress=lambda a, b: None, license_key=load_license_code())
        with open(dest, 'rb') as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        if digest == entry['sha256']:
            out('PASS R2 下载解密校验通过：%s' % name)
        else:
            out('FAIL SHA-256 不一致：%s' % name)
    except Exception as e:
        out('FAIL 下载失败：%s' % e)
    finally:
        try:
            shutil.rmtree(tmp_dir, ignore_errors=True)
        except Exception:
            pass

    try:
        lic = cloud_remote.fetch_license_payload(timeout=25)
        out('PASS 授权名单（R2 优先）验签通过（%d 条）'
            % len(lic.get('licenses') or {}))
    except Exception as e:
        out('FAIL 授权名单验签失败：%s' % e)

    text = os.linesep.join(lines) + os.linesep
    write_cloud_report(text)
    return 0 if 'FAIL' not in text else 1


def _device_cli(argv):
    """输出固化后的设备码（打包版无控制台，结果写 exe 同目录报告）。"""
    if '--device-code' not in argv:
        return None
    code = get_device_code_display()
    path = os.path.join(_diplay_app_dir(), 'device_code.txt')
    text = ('设备码（固定）：%s%s'
            '存储位置：%s%s'
            '该码首次运行生成后固化，激活一次即可一直使用。%s'
            % (code, os.linesep, path, os.linesep, os.linesep))
    try:
        print(text)
    except Exception:
        pass
    _write_status('device_code_status.txt', text)
    return 0


def cli_mode():
    """构建/发布检查用无界面模式；返回退出码，非 CLI 模式返回 None。"""
    device_exit = _device_cli(sys.argv[1:])
    if device_exit is not None:
        return device_exit
    cloud_exit = _cloud_cli(sys.argv[1:])
    if cloud_exit is not None:
        return cloud_exit
    sources_exit = _r2_cli(sys.argv[1:])
    if sources_exit is not None:
        return sources_exit
    pack_exit = _pack_cli(sys.argv[1:])
    if pack_exit is not None:
        return pack_exit
    args = {a.lower() for a in sys.argv[1:]}
    if '--version' in args:
        kind, message, hardened = build_info()
        try:
            print(f'DiPlay Toolbox v4.1 · {message}')
        except Exception:
            pass
        write_protection_report(kind + os.linesep + message + os.linesep)
        return 0
    if '--verify-protection' in args:
        kind, message, hardened = build_info()
        try:
            print(message)
        except Exception:
            pass
        write_protection_report(kind + os.linesep + message + os.linesep)
        return 0 if hardened else 1
    return None


# ============================ 自绘按钮与事件 ============================
def button_palette(style, state):
    disabled = (state == 'disabled')
    if disabled:
        return dict(fill='#F5F8FC', border='#E0E8F2', fg='#8B99AC', icon='#8B99AC')

    if style == 'primary':
        if state == 'hover':
            top, bottom = '#6DA1FF', '#3A70F2'
        elif state == 'pressed':
            top, bottom = '#4A83F5', '#2554CF'
        else:
            top, bottom = '#5B93FF', '#2F63E8'
        return dict(top=top, bottom=bottom, fg='#FFFFFF', icon='#FFFFFF')

    if style == 'secondary':
        return {
            'normal': dict(fill='#EFF5FD', border='#D6E4F5', fg='#325374', icon='#5E82A8'),
            'hover': dict(fill='#E4EEFC', border='#C2D8F0', fg='#1C3B5E', icon='#3D6A96'),
            'pressed': dict(fill='#DCE9FA', border='#C2D8F0', fg='#294C6F', icon='#5E82A8'),
        }[state if state in ('hover', 'pressed') else 'normal']

    if style == 'soft':
        return {
            'normal': dict(fill='#E8F1FF', border='#C9DDFB', fg='#2F6FED', icon='#2F6FED'),
            'hover': dict(fill='#DDEBFF', border='#B5D2F8', fg='#1F5CD6', icon='#1F5CD6'),
            'pressed': dict(fill='#D3E4FF', border='#B5D2F8', fg='#1C55C7', icon='#1C55C7'),
        }[state if state in ('hover', 'pressed') else 'normal']

    if style == 'ghost':
        return {
            'normal': dict(fill='#F7FAFF', border='#E2EBF7', fg='#68809C', icon='#7891AA'),
            'hover': dict(fill='#EFF6FF', border='#CFE0F3', fg='#35526F', icon='#4A7195'),
            'pressed': dict(fill='#E9F2FD', border='#CFE0F3', fg='#2E4B68', icon='#68809C'),
        }[state if state in ('hover', 'pressed') else 'normal']

    if style == 'icon':
        return {
            'normal': dict(fill='#F2F7FE', border='#DEE9F6', fg='#5F86AC', icon='#5F86AC'),
            'hover': dict(fill='#E8F2FF', border='#C9DDF3', fg='#2F6FED', icon='#2F6FED'),
            'pressed': dict(fill='#E1EDFD', border='#C9DDF3', fg='#2760CE', icon='#2760CE'),
        }[state if state in ('hover', 'pressed') else 'normal']

    if style == 'tab_off':
        return {
            'normal': dict(fill='#F7FAFF', border='#E7EFF9', fg='#8194A9', icon='#8194A9'),
            'hover': dict(fill='#EFF6FF', border='#D7E5F5', fg='#3A587C', icon='#3A587C'),
            'pressed': dict(fill='#EAF3FE', border='#D7E5F5', fg='#31506F', icon='#31506F'),
        }[state if state in ('hover', 'pressed') else 'normal']

    if style == 'tab_on':
        return dict(fill='#E6F0FF', border='#C6DBF8', fg='#235DB7', icon='#2F6FED')

    if style == 'seg_off':
        return {
            'normal': dict(fill='#F4F8FE', border='#E2EBF7', fg='#7C90A8', icon='#7C90A8'),
            'hover': dict(fill='#EDF5FF', border='#D3E3F6', fg='#3B5A7E', icon='#3B5A7E'),
            'pressed': dict(fill='#E8F2FE', border='#D3E3F6', fg='#34536F', icon='#34536F'),
        }[state if state in ('hover', 'pressed') else 'normal']

    if style == 'seg_on':
        if state == 'hover':
            top, bottom = '#6DA1FF', '#3A70F2'
        elif state == 'pressed':
            top, bottom = '#4A83F5', '#2554CF'
        else:
            top, bottom = '#5B93FF', '#2F63E8'
        return dict(top=top, bottom=bottom, fg='#FFFFFF', icon='#FFFFFF')

    if style == 'row':
        return {
            'normal': dict(fill='#FFFFFF', border=None, fg='#26364A', icon='#2F6FED'),
            'hover': dict(fill='#F2F8FF', border='#DCE9F9', fg='#173A60', icon='#2F6FED'),
            'pressed': dict(fill='#EAF4FF', border='#DCE9F9', fg='#173A60', icon='#1F5CD6'),
        }[state if state in ('hover', 'pressed') else 'normal']

    return dict(fill='#EFF5FD', border='#D6E4F5', fg=THEME['text'], icon=THEME['accent'])


class CanvasUI:
    """统一管理画布上的自绘按钮：悬停、按下、点击"""
    def __init__(self, canvas):
        self.canvas = canvas
        self.buttons = []
        self._hover = None
        self._pressed = None
        self._photos = []
        self._icons = {}
        self._fonts = {}
        canvas.bind('<Motion>', self._on_motion, add='+')
        canvas.bind('<Button-1>', self._on_press, add='+')
        canvas.bind('<ButtonRelease-1>', self._on_release, add='+')
        canvas.bind('<Leave>', self._on_leave, add='+')

    def photo(self, img):
        ph = ImageTk.PhotoImage(img, master=self.canvas)
        self._photos.append(ph)
        return ph

    def icon(self, name, size, color):
        key = (name, int(size), color)
        if key not in self._icons:
            self._icons[key] = self.photo(icon_image(name, int(size), color))
        return self._icons[key]

    def font(self, pt, bold=False, family='微软雅黑'):
        key = (pt, bold, family)
        if key not in self._fonts:
            self._fonts[key] = tkfont.Font(root=self.canvas, font=F(pt, bold, family))
        return self._fonts[key]

    def _find(self, x, y):
        for b in reversed(self.buttons):
            if b.hit(x, y, require_active=True):
                return b
        return None

    def _on_motion(self, e):
        b = self._find(e.x, e.y)
        if b is not self._hover:
            old = self._hover
            self._hover = b
            if old:
                old.draw()
            if b:
                b.draw()
            try:
                self.canvas.configure(cursor='hand2' if b else '')
            except Exception:
                pass

    def _on_press(self, e):
        b = self._find(e.x, e.y)
        if b:
            self._pressed = b
            b.draw()

    def _on_release(self, e):
        b = self._pressed
        self._pressed = None
        if b is None:
            return
        b.draw()
        if b.hit(e.x, e.y, require_active=True) and b.command:
            b.command()

    def _on_leave(self, e):
        if self._hover:
            self._hover.draw()
            self._hover = None
        try:
            self.canvas.configure(cursor='')
        except Exception:
            pass


class UIButton:
    def __init__(self, ui, x, y, w, h, text='', command=None, style='secondary',
                 icon=None, icon_size=13, font_pt=9.3, bold=False, radius=None,
                 visible=True, enabled=True, align='center', pad=14,
                 family='微软雅黑', sub=None, sub_pt=8.0, sub_color=None,
                 icon_color=None):
        self.ui = ui
        self.canvas = ui.canvas
        self.x, self.y, self.w, self.h = int(x), int(y), int(w), int(h)
        self.text = text
        self.command = command
        self.style = style
        self.icon = icon
        self.icon_size = int(icon_size)
        self.font_pt = font_pt
        self.bold = bold
        self.family = family
        self.radius = int(radius) if radius is not None else self.h // 2
        self.align = align
        self.pad = int(pad)
        self.sub = sub
        self.sub_pt = sub_pt
        self.sub_color = sub_color
        self.icon_color = icon_color
        self._visible = visible
        self._enabled = enabled
        self._photos = {}
        self._items = []
        self._bg = None
        self._icon_item = None
        self._txt = None
        self._sub_item = None
        self.ui.buttons.append(self)
        if self._visible:
            self.draw()

    def hit(self, x, y, require_active=False):
        if require_active and (not self._visible or not self._enabled):
            return False
        return self.x <= x <= self.x + self.w and self.y <= y <= self.y + self.h

    def contains(self, x, y):
        return self.hit(x, y, require_active=True)

    def _clear(self):
        for item in self._items:
            try:
                self.canvas.delete(item)
            except Exception:
                pass
        self._items = []
        self._bg = self._icon_item = self._txt = None

    def draw(self):
        if not self._visible:
            return
        self._clear()
        ui = self.ui
        if not self._enabled:
            state = 'disabled'
        elif ui._pressed is self:
            state = 'pressed'
        elif ui._hover is self:
            state = 'hover'
        else:
            state = 'normal'
        pal = button_palette(self.style, state)
        cache_key = (self.style, state)
        if cache_key not in self._photos:
            if 'top' in pal:
                img = rounded_image(self.w, self.h, self.radius, top=pal['top'], bottom=pal['bottom'])
            else:
                img = rounded_image(self.w, self.h, self.radius, fill=pal['fill'],
                                    border=pal.get('border'), bw=max(1, S(1)) if pal.get('border') else 0)
            self._photos[cache_key] = ui.photo(img)
        self._bg = self.canvas.create_image(self.x, self.y, anchor='nw',
                                            image=self._photos[cache_key])
        self._items.append(self._bg)

        fg = pal['fg']
        icon_color = self.icon_color or pal.get('icon', fg)
        font = ui.font(self.font_pt, self.bold, self.family)
        sub_font = ui.font(self.sub_pt, False, self.family)
        tw = font.measure(self.text) if self.text else 0
        sw = sub_font.measure(self.sub) if self.sub else 0
        gap = 6 if (self.icon and self.text) else 0
        iw = self.icon_size if self.icon else 0
        group = max(tw, sw) + (iw + gap if self.icon else 0)
        if self.align == 'left':
            x0 = self.x + self.pad
        else:
            x0 = self.x + (self.w - group) / 2
        dy = 1 if state == 'pressed' else 0
        cy = self.y + self.h / 2 + dy
        if self.icon:
            ph = ui.icon(self.icon, self.icon_size, icon_color)
            self._icon_item = self.canvas.create_image(x0 + iw / 2, cy, anchor='center', image=ph)
            self._items.append(self._icon_item)
            tx = x0 + iw + gap
        else:
            tx = x0
        if self.sub:
            # 主标题与副标题上下两行，左对齐
            ty = cy - S(9)
            self._txt = self.canvas.create_text(tx, ty, anchor='w', text=self.text,
                                                fill=fg, font=F(self.font_pt, self.bold, self.family))
            self._items.append(self._txt)
            self._sub_item = self.canvas.create_text(
                tx, cy + S(10), anchor='w', text=self.sub,
                fill=self.sub_color or THEME['muted'], font=F(self.sub_pt, False, self.family))
            self._items.append(self._sub_item)
        else:
            self._txt = self.canvas.create_text(tx, cy, anchor='w', text=self.text,
                                                fill=fg, font=F(self.font_pt, self.bold, self.family))
            self._items.append(self._txt)

    def set_enabled(self, enabled):
        enabled = bool(enabled)
        if self._enabled == enabled:
            return
        self._enabled = enabled
        if not enabled and self.ui._hover is self:
            self.ui._hover = None
        self.draw()

    def set_visible(self, visible):
        visible = bool(visible)
        if self._visible == visible:
            return
        self._visible = visible
        if not visible:
            if self.ui._hover is self:
                self.ui._hover = None
            self._clear()
        else:
            self.draw()

    def set_text(self, text):
        if self.text != text:
            self.text = text
            self.draw()

    def set_style(self, style):
        if self.style != style:
            self.style = style
            self._photos.clear()
            self.draw()


class TileButton(UIButton):
    """功能入口卡片：圆角底板 + 图标块 + 标题 + 副标题 + 右箭头。

    与 UIButton 一样挂在 CanvasUI.buttons 上，因此同样支持悬停、按下与点击。
    """

    sub = ''
    icon_name = ''
    icon_image = None
    tile = '#EEF4FE'
    tile_border = '#D7E6FA'
    icon_color = '#2F6FED'
    icon_tile = '#E3EDFC'

    def __init__(self, ui, x, y, w, h, text='', sub='', icon='', command=None,
                 tile='#EEF4FE', tile_border='#D7E6FA', icon_color='#2F6FED',
                 icon_tile='#E3EDFC', icon_image=None, font_pt=10.0):
        super().__init__(ui, x, y, w, h, text=text, command=command, style='row',
                         radius=12, font_pt=font_pt, bold=True)
        self.sub = sub
        self.icon_name = icon
        self.icon_image = icon_image
        self.tile = tile
        self.tile_border = tile_border
        self.icon_color = icon_color
        self.icon_tile = icon_tile
        self.draw()

    def draw(self):
        if not self._visible:
            return
        self._clear()
        ui = self.ui
        if not self._enabled:
            state = 'disabled'
        elif ui._pressed is self:
            state = 'pressed'
        elif ui._hover is self:
            state = 'hover'
        else:
            state = 'normal'

        if state == 'disabled':
            fill, border = '#F6F9FD', '#E4EBF4'
            title_color, sub_color, icon_color = '#93A3B8', '#A9B6C7', '#A9B6C7'
            icon_bg = '#EFF3F9'
        elif state == 'hover':
            fill, border = '#E9F1FE', '#BED5F6'
            title_color, sub_color, icon_color = '#1B4E96', THEME['muted'], self.icon_color
            icon_bg = self.icon_tile
        elif state == 'pressed':
            fill, border = '#DFEBFC', '#B7D0F4'
            title_color, sub_color, icon_color = '#1B4E96', THEME['muted'], self.icon_color
            icon_bg = self.icon_tile
        else:
            fill, border = self.tile, self.tile_border
            title_color, sub_color, icon_color = '#1F2C42', THEME['muted'], self.icon_color
            icon_bg = self.icon_tile

        img = rounded_image(self.w, self.h, self.radius, fill=fill,
                            border=border, bw=max(1, S(1)))
        self._bg = self.canvas.create_image(self.x, self.y, anchor='nw',
                                            image=ui.photo(img))
        self._items.append(self._bg)

        box = min(S(40), self.h - S(16))
        bx = self.x + S(12)
        by = self.y + (self.h - box) / 2
        icon_img = rounded_image(box, box, S(12), fill=icon_bg)
        self._items.append(self.canvas.create_image(bx, by, anchor='nw',
                                                   image=ui.photo(icon_img)))
        if self.icon_image:
            # 真实应用图标（商店等）：直接贴图，不画矢量图标
            target = max(8, int(box - S(8)))
            ph = ui.photo(self.icon_image.resize((target, target), RESAMPLE))
            self._items.append(self.canvas.create_image(
                bx + box / 2, by + box / 2, anchor='center', image=ph))
        elif self.icon_name:
            ph = ui.icon(self.icon_name, box - S(16), icon_color)
            self._items.append(self.canvas.create_image(
                bx + box / 2, by + box / 2, anchor='center', image=ph))

        tx = bx + box + S(10)
        # 文字区宽度上限：右侧要给箭头和锁标留位置，字体放大后不能压上去
        text_w = self.w - (tx - self.x) - S(38)
        # 功能模块入口的字号保持原样（用户要求这块不跟着全局放大走）
        title_font = F0(self.font_pt, True, self.family)
        sub_font = F0(8.0, False, self.family)
        # 两行文字：标题与副标题垂直居中成一组
        self._txt = self.canvas.create_text(
            tx, self.y + self.h / 2 - S(8), anchor='w', text=self.text,
            fill=title_color, font=title_font, width=text_w)
        self._items.append(self._txt)
        self._sub_item = self.canvas.create_text(
            tx, self.y + self.h / 2 + S(9), anchor='w', text=self.sub,
            fill=sub_color, font=sub_font, width=text_w)
        self._items.append(self._sub_item)

        if state != 'disabled':
            chev = ui.icon('chevron', S(13), '#93A9C4')
            self._items.append(self.canvas.create_image(
                self.x + self.w - S(20), self.y + self.h / 2,
                anchor='center', image=chev))


class FlatRadio(tk.Canvas):
    """自绘单选按钮（圆环 + 圆点 + 文字）。

    原生 tk.Radiobutton 的指示器在 Windows 上是 3D 弦月形，与本工具箱的
    扁平浅色风格不搭，这里改为纯 Canvas 绘制。

    用法：
        rb = FlatRadio(parent, '梧桐', var, 'wt', on_change=cb)
        rb.pack(side='left')
    """

    def __init__(self, master, text, variable, value, on_change=None,
                 bg=None, fg=None, font_pt=8.8, radius=7):
        self.bg = bg or THEME['inner']
        self.fg = fg or THEME['text']
        self.variable = variable
        self.value = value
        self.on_change = on_change
        self.text = text
        self.radius = radius
        self.font_pt = font_pt
        # 字体必须在 Canvas 初始化前按 master 取，
        # 用 tkfont.Font(root=self) 会依赖 self 已是 Tk 控件。
        self._font = tkfont.Font(root=master, font=F(font_pt))
        text_w = self._font.measure(text)
        self.d = S(radius * 2)
        self.w = self.d + S(6) + text_w + S(2)
        self.h = S(18)
        super().__init__(master, width=self.w, height=self.h, bg=self.bg,
                         highlightthickness=0, bd=0, cursor='hand2')
        self._hover = False
        self._draw()
        self.bind('<Enter>', lambda e: self._set_hover(True))
        self.bind('<Leave>', lambda e: self._set_hover(False))
        self.bind('<Button-1>', lambda e: self._select())
        # 变量变化时同步刷新（比如另一个被点选时本按钮要变灰）
        try:
            variable.trace_add('write', lambda *a: self._draw())
        except Exception:
            pass

    def _set_hover(self, on):
        if self._hover != on:
            self._hover = on
            self._draw()

    def _select(self):
        if self.variable.get() != self.value:
            self.variable.set(self.value)
        if self.on_change:
            self.on_change()

    def _draw(self):
        self.delete('all')
        selected = (self.variable.get() == self.value)
        cy = self.h / 2
        cx = self.d / 2
        ring = THEME['accent'] if selected else ('#9DB4CE' if self._hover else '#C3D2E4')
        self.create_oval(cx - self.d / 2, cy - self.d / 2,
                         cx + self.d / 2, cy + self.d / 2,
                         outline=ring, width=max(1, S(1.4)), fill=self.bg)
        if selected:
            r = S(3.4)
            self.create_oval(cx - r, cy - r, cx + r, cy + r,
                             fill=THEME['accent'], outline='')
        color = self.fg if (selected or self._hover) else '#7A8CA3'
        self.create_text(self.d + S(6), cy, anchor='w', text=self.text,
                         fill=color, font=self._font)


class SelectField(tk.Canvas):
    """自绘下拉选择框"""
    def __init__(self, master, w, h, card_bg, placeholder, command):
        super().__init__(master, width=w, height=h, bg=card_bg,
                         highlightthickness=0, bd=0, cursor='hand2')
        self.w, self.h = w, h
        self.placeholder = placeholder
        self.command = command
        self.value = ''
        self._photos = []
        self._normal = self._photo(rounded_image(w, h, S(10), fill=THEME['inner'], border='#DCE7F5'))
        self._hover = self._photo(rounded_image(w, h, S(10), fill='#F2F8FF', border='#BFD8F2'))
        self._bg = self.create_image(0, 0, anchor='nw', image=self._normal)
        self._font = tkfont.Font(root=self, font=F(9.3, family='Consolas'))
        self._txt = self.create_text(S(14), h / 2, anchor='w', text=placeholder,
                                     font=F(9.3, family='Consolas'), fill=THEME['dim'])
        chev = ImageTk.PhotoImage(icon_image('chevron', S(12), '#7C93AB'), master=self)
        self._photos.append(chev)
        self.create_image(w - S(17), h / 2, anchor='center', image=chev)
        self.bind('<Enter>', lambda e: self.itemconfigure(self._bg, image=self._hover))
        self.bind('<Leave>', lambda e: self.itemconfigure(self._bg, image=self._normal))
        self.bind('<Button-1>', lambda e: self.command())

    def _photo(self, img):
        ph = ImageTk.PhotoImage(img, master=self)
        self._photos.append(ph)
        return ph

    def set_value(self, text, muted=False):
        self.value = text
        disp = text
        max_w = self.w - S(48)
        while self._font.measure(disp) > max_w and len(disp) > 2:
            disp = disp[:-2] + '…'
        self.itemconfigure(self._txt, text=disp, fill=THEME['dim'] if muted else '#28455F')
        self.configure(cursor='hand2')


class CanvasScrollbar(tk.Canvas):
    """给自绘 Canvas 列表用的极简滚动条。

    Canvas 没有 Text/Listbox 的 yview()/yscrollcommand 协议，
    这里自己按 scrollregion 计算滑块位置。
    """

    def __init__(self, master, target, bg, width=6,
                 color='#B7CBE2', hover='#8AAACD'):
        super().__init__(master, width=width, height=10, bg=bg,
                         highlightthickness=0, bd=0)
        self.target = target
        self.color = color
        self.hover_color = hover
        self._first = 0.0
        self._last = 1.0
        self._hover = False
        self._drag = None
        self._line = self.create_line(0, 0, 0, 0,
                                      width=max(3, width - 2),
                                      capstyle='round', fill=color, state='hidden')
        self.bind('<Configure>', lambda e: self._redraw())
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)
        self.bind('<Button-1>', self._on_press)
        self.bind('<B1-Motion>', self._on_drag)
        self.bind('<ButtonRelease-1>', lambda e: setattr(self, '_drag', None))
        self.after(60, self._sync_from_target)

    # ---- 状态同步 ----
    def _sync_from_target(self):
        try:
            top = self.target.canvasy(0)
            total = self.target.winfo_height()
            region = self.target.cget('scrollregion')
            content = 0
            if region:
                parts = str(region).split()
                if len(parts) == 4:
                    content = float(parts[3]) - float(parts[1])
            if content > total > 0:
                self._first = max(0.0, min(1.0, -top / (content - total)))
                self._last = self._first + total / content
                self._redraw()
        except Exception:
            pass

    def _redraw(self):
        h = max(1, self.winfo_height())
        pad = 2
        span = max(1, h - 2 * pad)
        top = pad + span * self._first
        bottom = pad + span * self._last
        min_h = max(18, S(26))
        if bottom - top < min_h:
            mid = (top + bottom) / 2
            top = max(pad, mid - min_h / 2)
            bottom = min(h - pad, top + min_h)
            top = max(pad, bottom - min_h)
        if self._last - self._first >= 0.999:
            self.itemconfigure(self._line, state='hidden')
        else:
            self.coords(self._line, self.winfo_width() / 2, top,
                        self.winfo_width() / 2, bottom)
            self.itemconfigure(self._line, state='normal',
                               fill=self.hover_color if self._hover else self.color)

    def _on_enter(self, e=None):
        self._hover = True
        self._redraw()

    def _on_leave(self, e=None):
        self._hover = False
        self._redraw()

    def _on_press(self, e):
        self._drag = e.y
        self._scroll_to(e.y)

    def _on_drag(self, e):
        if self._drag is None:
            return
        self._scroll_to(e.y)

    def _scroll_to(self, y):
        h = max(1, self.winfo_height())
        try:
            region = self.target.cget('scrollregion')
            parts = str(region).split()
            content = float(parts[3]) - float(parts[1]) if len(parts) == 4 else 0
        except Exception:
            content = 0
        visible = self.target.winfo_height()
        if content <= visible:
            return
        ratio = max(0.0, min(1.0, (y - 2) / max(1, h - 4)))
        top = ratio * (content - visible)
        try:
            self.target.yview_moveto(ratio)
        except Exception:
            pass
        self._first = ratio
        self._last = ratio + visible / content
        self._redraw()


class SlimScrollbar(tk.Canvas):
    """与浅色控制台匹配的极简滚动条"""
    def __init__(self, master, text, bg, width=6, color='#B7CBE2', hover='#8AAACD'):
        super().__init__(master, width=width, height=10, bg=bg,
                         highlightthickness=0, bd=0)
        self.text = text
        self.color = color
        self.hover_color = hover
        self._first = 0.0
        self._last = 1.0
        self._hover = False
        self._drag = None
        self._line = self.create_line(0, 0, 0, 0,
                                      width=max(3, width - 2),
                                      capstyle='round', fill=color, state='hidden')
        text.configure(yscrollcommand=self._on_scroll)
        self.bind('<Configure>', lambda e: self._redraw())
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)
        self.bind('<Button-1>', self._on_press)
        self.bind('<B1-Motion>', self._on_drag)
        self.bind('<ButtonRelease-1>', lambda e: setattr(self, '_drag', None))
        self.after(60, lambda: self._on_scroll(*text.yview()))

    def _on_scroll(self, first, last):
        self._first, self._last = float(first), float(last)
        self._redraw()

    def _thumb(self):
        h = max(1, self.winfo_height())
        pad = 2
        span = max(1, h - 2 * pad)
        top = pad + span * self._first
        bottom = pad + span * self._last
        min_h = max(18, S(26))
        if bottom - top < min_h:
            mid = (top + bottom) / 2
            top = max(pad, mid - min_h / 2)
            bottom = min(h - pad, top + min_h)
            top = max(pad, bottom - min_h)
        return top, bottom, h, pad

    def _redraw(self):
        if self._last - self._first >= 0.999:
            self.itemconfigure(self._line, state='hidden')
            self.configure(cursor='')
            return
        top, bottom, h, pad = self._thumb()
        w = max(1, self.winfo_width())
        self.coords(self._line, w / 2, top, w / 2, bottom)
        self.itemconfigure(self._line, state='normal',
                           fill=self.hover_color if self._hover else self.color)
        self.configure(cursor='hand2')

    def _on_enter(self, event=None):
        self._hover = True
        self._redraw()

    def _on_leave(self, event=None):
        self._hover = False
        self._redraw()

    def _on_press(self, event):
        if self._last - self._first >= 0.999:
            return
        top, bottom, h, pad = self._thumb()
        if top - 2 <= event.y <= bottom + 2:
            self._drag = (event.y, self._first)
        else:
            span = max(1, h - 2 * pad)
            frac = (event.y - pad) / span
            vis = self._last - self._first
            self.text.yview_moveto(max(0.0, min(1.0, frac - vis / 2)))
            self._drag = None

    def _on_drag(self, event):
        if not self._drag:
            return
        _, _, h, _ = self._thumb()
        span = max(1, h - 4)
        delta = (event.y - self._drag[0]) / span
        self.text.yview_moveto(max(0.0, min(1.0, self._drag[1] + delta)))


# ============================ 授权验证 ============================
def _diplay_app_dir():
    """授权/设备码的本机配置目录；所有入口共用同一处。"""
    try:
        base = os.environ.get('APPDATA') or os.path.expanduser('~')
        folder = os.path.join(base, 'DiPlayToolbox')
        if not os.path.isdir(folder):
            os.makedirs(folder, exist_ok=True)
        return folder
    except Exception:
        return os.path.expanduser('~')


def get_device_fingerprint():
    """旧入口保留：返回与云端名单一致的紧凑设备码（固定，不再每次重算）。"""
    return get_device_code().replace('-', '')


# ---------- 云端授权（与 DiPlayKeyGen / 车机商店同一套 Ed25519 签名名单） ----------
# 授权名单是 diplay/apk/licenses.json，由 KeyGen 用 Ed25519 私钥签发；
# PC 端从 R2 主源拉、失败切 OSS 兜底，与车机商店读同一份签名名单。
# 校验流程：拉名单 → 验签 → 按设备码查条目 → 比对授权码 + 到期日。
# 联网时以云端名单为准（支持远程吊销）；断网才用本地签名缓存复验。
LIC_ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ'


def _lic_base32(data, use=7):
    """Crockford base32（与车机商店 License.base32 逐位一致）。"""
    out = []
    buf = 0
    bits = 0
    for i in range(min(use, len(data))):
        buf = (buf << 8) | (data[i] & 0xFF)
        bits += 8
        while bits >= 5:
            out.append(LIC_ALPHABET[(buf >> (bits - 5)) & 31])
            bits -= 5
            buf &= (1 << bits) - 1
    if bits > 0:
        out.append(LIC_ALPHABET[(buf << (5 - bits)) & 31])
    return ''.join(out)


def _lic_group(s, step=4):
    return '-'.join(s[i:i + step] for i in range(0, len(s), step))


def _lic_compact(value):
    """只留 Crockford 字母表字符，用于授权码/设备码比对。"""
    return ''.join(ch for ch in (value or '').upper() if ch in LIC_ALPHABET)


def _canon_device_code(value):
    """把名单里可能的紧凑 12 位码统一成 A1B2-C3D4-E5F6 形式。"""
    compact = _lic_compact(value)
    if len(compact) != 12:
        return ''
    return '-'.join(compact[i:i + 4] for i in range(0, 12, 4))


def _valid_device_code(value):
    return bool(_canon_device_code(value))


def _compute_device_code():
    """首次运行：按旧算法从本机硬件信息算一个设备码。"""
    try:
        mac = hex(uuid.getnode())[2:].upper()
        try:
            disk = subprocess.check_output(
                'wmic diskdrive get serialnumber',
                stderr=subprocess.STDOUT, shell=True
            ).decode().split('\n')[1].strip()
        except Exception:
            disk = ''
        info = platform.uname()
        raw = 'diplay-lic-v1|%s|%s|%s|%s' % (
            mac or '', disk, info.node or '', info.processor or '')
        h = hashlib.sha256(raw.encode('utf-8')).digest()
        return _lic_group(_lic_base32(h, 7), 4)
    except Exception:
        return '0000-0000-0000'


def _recover_device_code_from_license():
    """老用户兼容：从已缓存的签名名单 + 本机授权码反推原设备码。

    这样硬件枚举变化导致旧设备码漂移时，也不会要求用户重新激活。
    """
    try:
        base = _diplay_app_dir()
        lic_path = os.path.join(base, 'license.txt')
        cache_path = os.path.join(base, 'license_manifest.json')
        if not (os.path.isfile(lic_path) and os.path.isfile(cache_path)):
            return ''
        with open(lic_path, 'r', encoding='utf-8') as f:
            saved = _lic_compact(f.read().strip())
        if len(saved) < 8:
            return ''
        with open(cache_path, 'r', encoding='utf-8') as f:
            wrapper = json.load(f)
        payload = cloud_remote.verify_signed_manifest(wrapper, cloud_remote.LICENSE_PUBLIC_KEY_HEX)
        saved_digest = license_key_digest(saved)
        for key, entry in (payload.get('licenses') or {}).items():
            canonical = _canon_device_code(key)
            if not (canonical and isinstance(entry, dict)):
                continue
            # 指纹名单优先；兼容旧明文名单。
            d = str(entry.get('digest', '') or '').strip().lower()
            if d:
                if d == saved_digest:
                    return canonical
            elif _lic_compact(entry.get('key', '')) == saved:
                return canonical
    except Exception:
        pass
    return ''


def get_device_code():
    """PC 工具箱设备码（名单 key）：**首次生成后固化，之后每次打开相同**。

    车机取 ANDROID_ID + 型号 + 厂商 + 品牌；PC 首次运行时用 MAC + 磁盘序列号 +
    主机名 + CPU 算出同格式的 12 位码（SHA-256 → Crockford base32 → 4位分组），
    随即写入 %APPDATA%\\DiPlayToolbox\\device_code.txt。后续只读该文件，
    不再受 WMIC 顺序、网卡、CPU 字符串变化影响——激活一次即可一直用。
    """
    path = os.path.join(_diplay_app_dir(), 'device_code.txt')
    try:
        if os.path.isfile(path):
            with open(path, 'r', encoding='utf-8') as f:
                cached = _canon_device_code(f.read())
            if cached:
                return cached
    except Exception:
        pass
    code = _recover_device_code_from_license() or _compute_device_code()
    try:
        with open(path, 'w', encoding='utf-8') as f:
            f.write(code)
    except Exception:
        pass
    return code


def get_device_code_display():
    """对外展示/复制的设备码：纯码后面固定加 -PC（车机是 -CAR）。"""
    return get_device_code() + '-PC'


def lic_strip_suffix(s):
    """把展示码还原成名单 key：只认完整的 -PC / -CAR 字面后缀。"""
    t = (s or '').strip()
    for suf in ('-PC', '-CAR'):
        if len(t) >= len(suf) and t[-len(suf):].upper() == suf:
            return t[:-len(suf)]
    return t


def lic_normalize(s):
    """去分隔符、统一大小写，O→0、I/L→1（与云端 License.normalize 一致）。"""
    out = []
    for ch in (s or '').upper():
        if ch == 'O':
            ch = '0'
        elif ch in ('I', 'L'):
            ch = '1'
        if ch in LIC_ALPHABET:
            out.append(ch)
    return ''.join(out)


def _license_dir():
    return _diplay_app_dir()


def _license_store_path():
    return os.path.join(_license_dir(), 'license.txt')


def _license_cache_path():
    """缓存的签名名单（断网复验用）。"""
    return os.path.join(_license_dir(), 'license_manifest.json')


def save_license_code(code):
    try:
        with open(_license_store_path(), 'w', encoding='utf-8') as f:
            f.write(code.strip())
        return True
    except Exception:
        return False


def load_license_code():
    try:
        path = _license_store_path()
        if os.path.isfile(path):
            with open(path, 'r', encoding='utf-8') as f:
                return f.read().strip()
    except Exception:
        pass
    return ''


def save_license_cache(wrapper):
    try:
        with open(_license_cache_path(), 'w', encoding='utf-8') as f:
            json.dump(wrapper, f, ensure_ascii=False)
        return True
    except Exception:
        return False


def load_license_cache():
    try:
        path = _license_cache_path()
        if os.path.isfile(path):
            with open(path, 'r', encoding='utf-8') as f:
                return json.load(f)
    except Exception:
        pass
    return None


def grant_from_manifest(payload, device_id):
    """验证签名名单并按设备码取出授权条目。返回 (grant, err)。

    grant 结构与车机端一致：{'key':..., 'expire':..., 'note':...}。
    """
    if not isinstance(payload, dict):
        return None, '授权名单格式错误'
    licenses = payload.get('licenses') or {}
    key = lic_normalize(lic_strip_suffix(device_id))
    entry = licenses.get(key)
    if not isinstance(entry, dict):
        return None, '设备码不在授权名单中'
    return entry, ''


def license_key_digest(code):
    """授权码指纹：SHA-256 前 8 字节 hex（与发码工具/商店名单一致）"""
    return hashlib.sha256(lic_normalize(code).encode('utf-8')).hexdigest()[:16]


def license_grant_valid(grant, code):
    """授权码是否匹配且未过期。返回 (ok, msg)。"""
    if not isinstance(grant, dict):
        return False, '设备码不在授权名单中，请联系卖家开通'
    got = lic_normalize(code)
    # 安全加固：优先比对指纹（名单不再存明文授权码）；兼容旧明文名单。
    digest = str(grant.get('digest', '') or '').strip().lower()
    if digest:
        if len(got) < 8 or license_key_digest(got) != digest:
            return False, '授权码不正确，请核对后重试'
    else:
        want = lic_normalize(grant.get('key', ''))
        if len(want) < 8 or want != got:
            return False, '授权码不正确，请核对后重试'
    expire = str(grant.get('expire', '') or '').strip()
    if expire:
        try:
            end = datetime.strptime(expire, '%Y-%m-%d').date()
            # 到期日当天仍可用，次日零点算过期（与车机端一致）
            if date.today() > end + timedelta(days=1):
                return False, '授权已过期（%s），请续期' % expire
        except Exception:
            return False, '授权到期日格式错误'
    return True, ''


def check_license_cloud_ex(code, device_id, online=True):
    """用云端签名名单校验。返回 (ok, msg, payload, source)。

    source: 'cloud'=本次联网拉到的云端名单；'cache'=断网时的本地签名缓存；
            ''=没有可用名单。

    online=True 时以 R2（失败切 OSS）最新名单为准：云端可达时即使本地缓存
    显示已授权，只要名单里移除了设备码就立刻判为失效——这就是远程吊销。
    只有两个云端源都不可达时才退回缓存，且明确标出 source='cache'。
    """
    if not code:
        return False, '请输入授权码', None, ''
    payload = None
    source = ''
    last_err = ''
    if online:
        try:
            payload, wrapper = cloud_remote.fetch_license_payload_ex()
            source = 'cloud'
            # 缓存完整签名 wrapper，断网复验时仍走同一套 Ed25519 验签
            save_license_cache(wrapper)
        except Exception as e:
            last_err = str(e)
    if payload is None:
        cached = load_license_cache()
        if cached:
            try:
                payload = cloud_remote.verify_signed_manifest(cached, cloud_remote.LICENSE_PUBLIC_KEY_HEX)
                source = 'cache'
            except Exception as e:
                last_err = '本地授权名单校验失败：%s' % e
    if payload is None:
        return False, '云端授权名单读取失败：%s' % (last_err or '无可用名单'), None, ''
    grant, err = grant_from_manifest(payload, device_id)
    if err:
        return False, err, payload, source
    ok, msg = license_grant_valid(grant, code)
    return ok, msg, payload, source


def check_license_cloud(code, device_id, online=True):
    """兼容旧调用：返回 (ok, msg, payload)。"""
    ok, msg, payload, _source = check_license_cloud_ex(
        code, device_id, online=online)
    return ok, msg, payload


def has_valid_license(online=False):
    """本机是否已有可用授权；默认读缓存快速判断，联网复验用 online=True。"""
    code = load_license_code()
    if not code:
        return False
    try:
        ok, _, _, _source = check_license_cloud_ex(
            code, get_device_code(), online=online)
        return ok
    except Exception:
        return False


class LicenseWindow:
    """授权验证窗口"""
    def __init__(self, master):
        self.master = master
        init_scale(master)
        self.base_dir = get_base_dir()
        self.W, self.H = S(520), S(470)

        self.master.title("DiPlay 工具箱 · 设备授权")
        self.master.resizable(False, False)
        self.master.configure(bg=THEME['bg_bottom'])
        center_window(self.master, self.W, self.H)
        set_window_icon(self.master, self.base_dir)

        self.device_id = get_device_fingerprint()
        self.placeholder = "粘贴授权许可证…"
        self._placeholder_active = False
        self._build()
        self.master.bind('<Return>', lambda e: self.validate_license())

    # ---------- 绘制 ----------
    def _build(self):
        self.canvas = tk.Canvas(self.master, width=self.W, height=self.H,
                                highlightthickness=0, bd=0, bg=THEME['bg_bottom'])
        self.canvas.pack(fill='both', expand=True)
        self.ui = CanvasUI(self.canvas)

        bg = make_background(self.W, self.H)
        self.canvas.create_image(0, 0, anchor='nw', image=self.ui.photo(bg))

        paste_card(self.canvas, self.ui, 18, 18, 484, 434, 20)

        # Logo + 标题
        self.canvas.create_image(S(59), S(49), anchor='center',
                                 image=self.ui.photo(glow_image(S(84), '#8FB6EA', 32)))
        draw_app_logo(self.canvas, self.ui, self.base_dir, 36, 26, 46, 14)
        draw_text(self.canvas, 94, 30, 'DiPlay 工具箱', 16.5, THEME['text'], bold=True)
        draw_text(self.canvas, 94, 58, '设备授权验证 · License Activation', 8.3, THEME['muted'])

        # 安全标签
        paste_round(self.canvas, self.ui, 392, 34, 92, 26, 13,
                    fill='#EDF5FF', border='#D4E5FA')
        put_icon(self.canvas, self.ui, 406, 47, 11, 'shield', THEME['accent'])
        draw_text(self.canvas, 418, 47, '安全验证', 7.8, THEME['accent'], anchor='w')

        self.canvas.create_line(S(36), S(92), S(484), S(92), fill=THEME['line'])

        # 设备码
        put_icon(self.canvas, self.ui, 42, 109, 12, 'shield', THEME['accent'])
        draw_text(self.canvas, 54, 109, '设备唯一标识码', 8.8, THEME['muted'], anchor='w')
        draw_text(self.canvas, 484, 109, '一机一码', 7.8, THEME['dim'], anchor='e')

        paste_round(self.canvas, self.ui, 36, 128, 448, 38, 10,
                    fill=THEME['inner'], border='#DCE7F5')
        self.device_entry = tk.Entry(
            self.canvas, font=F(10, family='Consolas'), bg=THEME['inner'],
            fg=THEME['accent'], readonlybackground=THEME['inner'], relief='flat', bd=0,
            highlightthickness=0, takefocus=0, justify='left')
        self.canvas.create_window(S(52), S(135), anchor='nw', width=S(330), height=S(24),
                                  window=self.device_entry)
        self.device_entry.configure(state='normal')
        self.device_entry.insert(0, self.device_id)
        self.device_entry.configure(state='readonly')

        self.copy_btn = UIButton(self.ui, S(406), S(133), S(64), S(28), '复制',
                                 command=self._copy_device_id, style='soft',
                                 icon='copy', icon_size=11, font_pt=8.3, radius=S(8))

        # 授权码
        put_icon(self.canvas, self.ui, 42, 190, 12, 'key', THEME['accent'])
        draw_text(self.canvas, 54, 190, '授权许可证', 8.8, THEME['muted'], anchor='w')
        draw_text(self.canvas, 484, 190, '与设备绑定 · 不可转让', 7.8, THEME['dim'], anchor='e')

        self._field_normal = self.ui.photo(rounded_image(S(448), S(42), S(10),
                                                         fill=THEME['inner'], border='#DCE7F5'))
        self._field_focus = self.ui.photo(rounded_image(S(448), S(42), S(10),
                                                        fill='#F2F8FF', border=THEME['accent']))
        self._field_item = self.canvas.create_image(S(36), S(204), anchor='nw', image=self._field_normal)

        self.license_entry = tk.Entry(
            self.canvas, font=F(10, family='Consolas'), bg=THEME['inner'],
            fg=THEME['muted'], insertbackground=THEME['accent'], relief='flat', bd=0,
            highlightthickness=0, selectbackground='#CFE3FF', selectforeground='#173A60')
        self.canvas.create_window(S(52), S(214), anchor='nw', width=S(414), height=S(24),
                                  window=self.license_entry)
        self.license_entry.bind('<FocusIn>', self._on_license_focus_in)
        self.license_entry.bind('<FocusOut>', self._on_license_focus_out)
        self.license_entry.bind('<KeyPress>', lambda e: self._set_error(''))

        self.error_item = draw_text(self.canvas, 36, 254, '', 8.3, THEME['danger'])

        self.validate_btn = UIButton(self.ui, S(36), S(276), S(448), S(46), '验证并进入',
                                     command=self.validate_license, style='primary',
                                     icon='arrow_right', icon_size=14, font_pt=10,
                                     bold=True, radius=S(12))

        self.canvas.create_line(S(36), S(344), S(484), S(344), fill=THEME['line'])

        # 获取地址
        f_small = self.ui.font(8.8)
        label = '获取授权：'
        draw_text(self.canvas, 36, 362, label, 8.8, THEME['muted'])
        lx = 36 + f_small.measure(label) / max(1, _SCALE)
        link = self.canvas.create_text(S(lx), S(362), anchor='nw', text='',
                                       fill=THEME['accent'], font=F(8.8))
        bbox = self.canvas.bbox(link)
        underline = self.canvas.create_line(bbox[0], bbox[3] + S(1), bbox[2], bbox[3] + S(1),
                                            fill='#AFC9EA')
        for item in (link, underline):
            self.canvas.tag_bind(item, '<Button-1>',
                                 lambda e: None)
            self.canvas.tag_bind(item, '<Enter>', lambda e: self.canvas.configure(cursor='hand2'))
            self.canvas.tag_bind(item, '<Leave>', lambda e: self.canvas.configure(cursor=''))

        draw_text(self.canvas, 36, 392, '本工具箱完全免费 · 若付费购买，请立即申请退款',
                  8.2, THEME['warn'])
        draw_text(self.canvas, 260, 432, 'DiPlay Toolbox v4.1 · 抖音 智能化小安',
                  7.8, THEME['dim'], anchor='center')

        self.license_entry.focus_set()

    # ---------- 交互 ----------
    def _on_license_focus_in(self, event=None):
        self.canvas.itemconfigure(self._field_item, image=self._field_focus)
        self._set_error('')
        if self._placeholder_active:
            self.license_entry.delete(0, 'end')
            self.license_entry.configure(fg=THEME['text'])
            self._placeholder_active = False

    def _on_license_focus_out(self, event=None):
        self.canvas.itemconfigure(self._field_item, image=self._field_normal)
        if not self.license_entry.get().strip():
            self._placeholder_active = True
            self.license_entry.configure(fg=THEME['dim'])
            self.license_entry.insert(0, self.placeholder)

    def _copy_device_id(self):
        self.master.clipboard_clear()
        self.master.clipboard_append(self.device_id)
        self.copy_btn.set_text('已复制')
        self.master.after(1400, lambda: self.copy_btn.set_text('复制'))

    def _set_error(self, message):
        self.canvas.itemconfigure(self.error_item, text=message)

    # 在LicenseWindow类中添加调试方法
    def debug_validation(self):
        """验证逻辑调试工具"""
        test_code = "2025-02-17T11:46:00#F58994D7"
        print("调试验证结果:", self.check_license(test_code, self.device_id))
        print("当前设备ID:", self.device_id)

    def validate_license(self):
        """执行验证逻辑"""
        code = self.license_entry.get().strip()
        if self._placeholder_active or not code:
            self._set_error('请输入授权许可证后再验证')
            return
        if self.check_license(code, self.device_id):
            self.master.destroy()
            self.start_main_app()
        else:
            self._set_error('授权码无效或已过期，请核对后重试')

    @staticmethod
    def check_license(code: str, device_id: str) -> bool:
        try:
            time_str, signature = code.split('#', 1)
            try:
                expire_time = datetime.fromisoformat(time_str)
            except ValueError:
                return False
            if datetime.utcnow() > expire_time:
                print("授权已过期")
                return False
            raw_data = f"{time_str}|{device_id}"
            hmac_obj = hmac.new(
                key=b"!~#$XiaoAn@2025%$#@!~666",
                msg=raw_data.encode('utf-8'),
                digestmod=hashlib.sha256
            )
            expected_sign = hmac_obj.hexdigest()[:8].upper()
            return signature == expected_sign
        except (ValueError, IndexError) as e:
            print(f"授权码格式错误: {str(e)}")
            return False
        except Exception as e:
            print(f"验证异常: {str(e)}")
            return False

    def start_main_app(self):
        root = tk.Tk()
        ADBToolBox(root)
        root.mainloop()


class ActivationDialog(tk.Toplevel):
    """功能级授权激活弹层。

    云端商店需要授权激活后才能下载安装（页面本身可以查看）；校验方案与车机商店、
    DiPlayKeyGen 完全一致：云端 Ed25519 签名名单 → 按设备码查条目 →
    比对授权码 + 到期日。激活后缓存整份签名名单，断网也能复验。
    """

    def __init__(self, master, on_success=None, on_close=None, feature='该功能'):
        super().__init__(master)
        self.master = master
        self.on_success = on_success
        self.on_close = on_close
        self.feature = feature
        init_scale(self)
        self.base_dir = get_base_dir()
        # 用户要求精简：去掉副标题、徽标与各处小字说明，窗口相应缩小
        self.W, self.H = S(468), S(408)

        self.title('DiPlay 工具箱 · 功能激活')
        self.resizable(False, False)
        self.configure(bg=THEME['bg_bottom'])
        center_window(self, self.W, self.H)
        set_window_icon(self, self.base_dir)
        try:
            self.transient(master)
        except Exception:
            pass

        self.device_id = get_device_code()
        self.device_display = get_device_code_display()
        self.placeholder = '粘贴授权码…'
        self._placeholder_active = False
        self._build()
        self.bind('<Return>', lambda e: self.validate_license())
        self.protocol('WM_DELETE_WINDOW', self.close)

    # ---------- 绘制 ----------
    def _build(self):
        self.canvas = tk.Canvas(self, width=self.W, height=self.H,
                                highlightthickness=0, bd=0, bg=THEME['bg_bottom'])
        self.canvas.pack(fill='both', expand=True)
        self.ui = CanvasUI(self.canvas)

        bg = make_background(self.W, self.H)
        self.canvas.create_image(0, 0, anchor='nw', image=self.ui.photo(bg))
        # 卡片四周留 16，宽 436、高 376 → 右边 452、底边 392，都在 468×408 内
        paste_card(self.canvas, self.ui, 16, 16, 436, 376, 20)

        # ===== 头部：Logo + 标题 =====
        self.canvas.create_image(S(54), S(48), anchor='center',
                                 image=self.ui.photo(glow_image(S(76), '#8FB6EA', 32)))
        draw_app_logo(self.canvas, self.ui, self.base_dir, 32, 26, 44, 13)
        draw_text(self.canvas, 90, 36, 'DiPlay 工具箱', 15.5, THEME['text'], bold=True)

        self.canvas.create_line(S(36), S(84), S(432), S(84), fill=THEME['line'])

        # ===== 提示：哪个功能需要授权 =====
        draw_text(self.canvas, 36, 102, '「%s」需要授权激活后使用' % self.feature,
                  9.6, THEME['text'], bold=True, anchor='w')

        # ===== 设备码（发给卖家生成授权码）=====
        put_icon(self.canvas, self.ui, 42, 132, 12, 'shield', THEME['accent'])
        draw_text(self.canvas, 54, 132, '本机设备码', 8.8, THEME['muted'], anchor='w')

        paste_round(self.canvas, self.ui, 36, 148, 396, 40, 10,
                    fill=THEME['inner'], border='#DCE7F5')
        self.device_entry = tk.Entry(
            self.canvas, font=F(10.5, family='Consolas'), bg=THEME['inner'],
            fg=THEME['accent'], readonlybackground=THEME['inner'], relief='flat',
            bd=0, highlightthickness=0, takefocus=0, justify='left')
        self.canvas.create_window(S(52), S(156), anchor='nw', width=S(282),
                                  height=S(25), window=self.device_entry)
        self.device_entry.configure(state='normal')
        self.device_entry.insert(0, self.device_display)
        self.device_entry.configure(state='readonly')

        self.copy_btn = UIButton(self.ui, S(344), S(153), S(80), S(30), '复制',
                                 command=self._copy_device_id, style='soft',
                                 icon='copy', icon_size=11, font_pt=8.4, radius=S(8))

        # ===== 授权码输入 =====
        put_icon(self.canvas, self.ui, 42, 204, 12, 'key', THEME['accent'])
        draw_text(self.canvas, 54, 204, '授权码', 8.8, THEME['muted'], anchor='w')

        self._field_normal = self.ui.photo(rounded_image(S(396), S(44), S(10),
                                                         fill=THEME['inner'],
                                                         border='#DCE7F5'))
        self._field_focus = self.ui.photo(rounded_image(S(396), S(44), S(10),
                                                        fill='#F2F8FF',
                                                        border=THEME['accent']))
        self._field_item = self.canvas.create_image(S(36), S(220), anchor='nw',
                                                   image=self._field_normal)

        self.license_entry = tk.Entry(
            self.canvas, font=F(10.5, family='Consolas'), bg=THEME['inner'],
            fg=THEME['muted'], insertbackground=THEME['accent'], relief='flat',
            bd=0, highlightthickness=0, selectbackground='#CFE3FF',
            selectforeground='#173A60')
        self.canvas.create_window(S(52), S(230), anchor='nw', width=S(364),
                                  height=S(25), window=self.license_entry)
        self.license_entry.bind('<FocusIn>', self._on_license_focus_in)
        self.license_entry.bind('<FocusOut>', self._on_license_focus_out)
        self.license_entry.bind('<KeyPress>', lambda e: self._set_error(''))

        self.error_item = draw_text(self.canvas, 36, 274, '', 8.5, THEME['danger'])

        # ===== 按钮 =====
        self.validate_btn = UIButton(self.ui, S(36), S(292), S(264), S(44),
                                     '验证并激活',
                                     command=self.validate_license, style='primary',
                                     icon='arrow_right', icon_size=14, font_pt=10,
                                     bold=True, radius=S(12))
        self.cancel_btn = UIButton(self.ui, S(310), S(292), S(122), S(44),
                                   '暂不激活', command=self.close, style='secondary',
                                   font_pt=10, radius=S(12))

        # ===== 底部：获取授权链接 =====
        self.canvas.create_line(S(36), S(350), S(432), S(350), fill=THEME['line'])
        f_small = self.ui.font(8.8)
        label = '获取授权：'
        draw_text(self.canvas, 36, 359, label, 8.8, THEME['muted'])
        lx = 36 + f_small.measure(label) / max(1, _SCALE)
        link = self.canvas.create_text(S(lx), S(359), anchor='nw', text='',
                                       fill=THEME['accent'], font=F(8.8))
        bbox = self.canvas.bbox(link)
        self.canvas.create_line(bbox[0], bbox[3] + S(1), bbox[2], bbox[3] + S(1),
                                fill='#AFC9EA')
        for item in (link,):
            self.canvas.tag_bind(item, '<Button-1>',
                                 lambda e: None)
            self.canvas.tag_bind(item, '<Enter>',
                                 lambda e: self.canvas.configure(cursor='hand2'))
            self.canvas.tag_bind(item, '<Leave>',
                                 lambda e: self.canvas.configure(cursor=''))

        self.license_entry.focus_set()

    # ---------- 交互 ----------
    def _on_license_focus_in(self, event=None):
        self.canvas.itemconfigure(self._field_item, image=self._field_focus)
        self._set_error('')
        if self._placeholder_active:
            self.license_entry.delete(0, 'end')
            self.license_entry.configure(fg=THEME['text'])
            self._placeholder_active = False

    def _on_license_focus_out(self, event=None):
        self.canvas.itemconfigure(self._field_item, image=self._field_normal)
        if not self.license_entry.get().strip():
            self._placeholder_active = True
            self.license_entry.configure(fg=THEME['dim'])
            self.license_entry.insert(0, self.placeholder)

    def _copy_device_id(self):
        try:
            self.clipboard_clear()
            self.clipboard_append(getattr(self, 'device_display', self.device_id))
        except Exception:
            pass
        self.copy_btn.set_text('已复制')
        self.after(1400, lambda: self.copy_btn.set_text('复制'))

    def _set_error(self, message):
        self.canvas.itemconfigure(self.error_item, text=message)

    def validate_license(self):
        code = self.license_entry.get().strip()
        if self._placeholder_active or not code:
            self._set_error('请输入授权码后再验证')
            return
        self._set_error('正在连接云端校验授权…')
        self.validate_btn.set_enabled(False)
        self.cancel_btn.set_enabled(False)

        def worker():
            ok, msg, _ = check_license_cloud(code, self.device_id, online=True)
            try:
                self.after(0, lambda: self._validate_done(ok, msg, code))
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _validate_done(self, ok, msg, code):
        try:
            self.validate_btn.set_enabled(True)
            self.cancel_btn.set_enabled(True)
        except Exception:
            pass
        if ok:
            save_license_code(code)
            self.close()
            if self.on_success:
                try:
                    self.on_success(code)
                except Exception:
                    pass
        else:
            self._set_error(msg)

    def close(self):
        try:
            self.grab_release()
        except Exception:
            pass
        # 关窗必须清掉主程序里的引用，否则下次点安装时
        # _request_activation 会 lift 这个已销毁的窗口后直接 return，
        # 表现为「授权弹窗关掉后再点就不弹了」。
        try:
            if self.on_close:
                self.on_close()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass


# ============================ 主工具箱 ============================
class ADBToolBox:
    # 内容区（指南 / 日志 / 直装 / 签名 / 云端 / 商店 / 终端）统一版面宽度
    GUIDE_W = 544

    def __init__(self, master):
        self.master = master
        init_scale(master)
        self.base_dir = get_base_dir()
        self.W, self.H = S(1024), S(800)

        self.master.title("DiPlay 安装工具箱 v4.1 · 智能化小安")
        self.master.configure(bg=THEME['bg_bottom'])
        # 允许放大窗口；最小尺寸就是刚好完整显示内容的自适应尺寸
        self.master.resizable(True, True)
        self.master.minsize(self.W, self.H)
        set_window_icon(self.master, self.base_dir)
        center_window(self.master, self.W, self.H)

        self.verify_resources()

        # 状态
        self.devices = []
        self._device_id = ''
        self.current_device = tk.StringVar(master, '')
        self.system_var = tk.StringVar(master, '')
        self._busy = False
        self._devices_loading = False
        self._tab = 'guide'
        self._flash_active = False
        self._flash_job = None
        self._popup = None
        self._platform_popup = None
        self._support = None
        self._queue = queue.Queue()
        self._feature_rows = []
        # 直装 / 云端商店状态
        self._local_apk = ''
        self._local_pkg = ''
        self._local_ver = ''
        self._cloud_items = []
        self._cloud_payload = None
        self._cloud_selected = None
        self._cloud_categories = ['全部']
        # 签名状态
        self._sign_apk = ''
        self._sign_pkg = ''
        self._signed_apk = ''
        # 授权状态：云端商店 / DiPlay 商店 需要激活才能用
        self._licensed = has_valid_license()
        self._license_source = 'cache' if self._licensed else ''
        self._license_refresh_job = None
        self._activation = None
        self._pending_tab = None
        self._pending_action = ''
        # 刚装好的应用（各页面的「启动应用」按钮用）
        self._last_launch_pkg = ''
        self._last_launch_name = ''
        self._launch_btns = []

        self.build_ui()
        self._build_guide()
        self._initial_logs()
        # 界面缩放：Ctrl + / Ctrl - / Ctrl 0，或右键点标题
        self.master.bind('<Control-plus>', lambda e: self._ui_zoom(0.08))
        self.master.bind('<Control-equal>', lambda e: self._ui_zoom(0.08))
        self.master.bind('<Control-minus>', lambda e: self._ui_zoom(-0.08))
        self.master.bind('<Control-0>', lambda e: self._ui_zoom(reset=True))
        # 纯离线版：不拉取远程清单，只用内置资源。

        self._poll_job = self.master.after(90, self._poll_queue)
        self.master.protocol('WM_DELETE_WINDOW', self._on_close)
        self.refresh_devices(silent=True)

    def _on_close(self):
        for job in (getattr(self, '_poll_job', None), getattr(self, '_flash_job', None),
                    getattr(self, '_license_refresh_job', None)):
            if job:
                try:
                    self.master.after_cancel(job)
                except Exception:
                    pass
        try:
            self.master.destroy()
        except Exception:
            pass

    def _ui_zoom(self, delta=0.0, reset=False):
        """保存缩放比例并重启界面（整页按同一比例重建，不会错位）。"""
        current = read_ui_scale_override() or _SCALE or 1.0
        if reset:
            try:
                path = _ui_scale_path()
                if path and os.path.isfile(path):
                    os.remove(path)
            except Exception:
                pass
        else:
            new_scale = round(max(0.60, min(1.60, current + delta)), 2)
            if abs(new_scale - current) < 0.01:
                return
            save_ui_scale_override(new_scale)
        try:
            if getattr(sys, 'frozen', False) or '__compiled__' in globals():
                args = [sys.executable] + sys.argv[1:]
            else:
                args = [sys.executable, os.path.abspath(__file__)] + sys.argv[1:]
            kwargs = {'cwd': os.getcwd()}
            if os.name == 'nt':
                kwargs['creationflags'] = CREATE_NO_WINDOW
            subprocess.Popen(args, **kwargs)
        except Exception as e:
            messagebox.showerror('错误', '重启界面失败：%s' % e)
            return
        self.master.destroy()

    def _show_zoom_menu(self, event):
        menu = tk.Menu(self.master, tearoff=0)
        menu.add_command(label='放大界面  (Ctrl +)',
                         command=lambda: self._ui_zoom(0.08))
        menu.add_command(label='缩小界面  (Ctrl -)',
                         command=lambda: self._ui_zoom(-0.08))
        menu.add_separator()
        menu.add_command(label='恢复自动适应屏幕  (Ctrl 0)',
                         command=lambda: self._ui_zoom(reset=True))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    # ---------- 基础资源 ----------
    def get_base_dir(self):
        return get_base_dir()

    def verify_resources(self):
        # 只把 adb 列为硬性必需项。
        # APK 不再内置在 exe 里，安装时按平台从云端下载，因此缺包不再阻断启动；
        # 仍保留一次核对，把缺的组记下来在日志里提示（离线无网时才真正影响安装）。
        # 图标 / AdbWinApi.dll / AdbWinUsbApi.dll 缺失不影响主界面启动。
        required_groups = [
            ('wt-DiPlay-jyj.apk',),
            ('wt-DiPlay-fxb.apk',),
            ('fy-DiPlay-jyj.apk',), ('fy-DiPlay-fxb.apk',),
            ('cs75p-DiPlay-jyj.apk', 'cs75p-DiPlay.apk'),
            ('cs75p-DiPlay-fxb.apk',), ('cs75p-CarUp.apk',),
            ('cs75p-xbq.apk',), ('cs75p-carlink.apk',),
            ('cs75p-DiPlayStore.apk',),
            ('wt-CarUp.apk',), ('fy-CarUp.apk',),
            ('wt-xbq.apk',), ('wt-carlink.apk',),
            ('wt-DiPlayStore.apk',),
            ('fy-xbq.apk',), ('fy-carlink.apk',),
            ('fy-DiPlayStore.apk',),
            ('wt-OpenHC.apk',), ('fy-OpenHC.apk',),
            ('cs75p-OpenHC.apk',),
        ]
        packed_exe = apk_pack.find_pack_exe()
        packed_names = set()
        if packed_exe:
            try:
                packed_names = set(apk_pack.read_index(packed_exe)['files'])
            except Exception as e:
                messagebox.showerror("错误", f"内置安装包损坏：{e}")
                sys.exit(1)
        self._packed_names = packed_names

        cloud_error = ''
        self._cloud_source = 'embedded'
        self._cloud_remote_error = ''
        try:
            self._cloud_manifest = cloud_apk.load_manifest(self.base_dir)
        except Exception as e:
            self._cloud_manifest = None
            cloud_error = str(e)
        if self._cloud_manifest:
            # 本地清单同样切到 R2 下载源（清单本身仍取自 OSS，车机商店不受影响）
            self._cloud_manifest = cloud_apk.use_r2_source(self._cloud_manifest)
        else:
            self._cloud_source = ''
        cloud_names = cloud_apk.manifest_names(self._cloud_manifest)

        missing = []
        for group in required_groups:
            on_disk = any(find_local_apk(self.base_dir, f)
                          for f in group)
            in_pack = any(f in packed_names for f in group)
            in_cloud = any(f in cloud_names for f in group)
            if not on_disk and not in_pack and not in_cloud:
                missing.append(' 或 '.join(group))
        self._missing_apk_groups = missing
        self._cloud_manifest_error = cloud_error

        # adb.exe 是安装/启动功能的硬性依赖；图标与两个 USB DLL 缺失不阻断启动。
        if not find_local_apk(self.base_dir, 'adb.exe'):
            messagebox.showerror(
                "错误", "缺失文件：adb.exe\n\n请使用完整的单文件版程序。")
            sys.exit(1)

    # 纯离线版：不使用远程签名清单，启动时只加载内置资源。

    # ---------- 界面搭建 ----------
    def build_ui(self):
        # 外层随窗口伸缩，画布保持完整内容尺寸并居中：放大窗口不会拉伸变形，
        # minsize 保证不会缩到裁切按钮。
        outer = tk.Frame(self.master, bg=THEME['bg_bottom'])
        outer.pack(fill='both', expand=True)
        self._ui_outer = outer
        self.canvas = tk.Canvas(outer, width=self.W, height=self.H,
                                highlightthickness=0, bd=0, bg=THEME['bg_bottom'])
        self.canvas.pack(anchor='center')
        self.ui = CanvasUI(self.canvas)

        self.canvas.create_image(0, 0, anchor='nw',
                                 image=self.ui.photo(make_background(self.W, self.H)))

        self._draw_header()
        self._draw_left_panel()
        self._draw_system_card()
        self._draw_device_card()
        self._draw_space_card()
        self._draw_feature_card()
        # 授权标识（云端商店 / DiPlay 商店 需要激活）
        self._sync_license_ui()
        # 启动后异步拉一次最新云端名单：云端可达即以此为准（支持远程吊销）

    def _draw_header(self):
        c, ui = self.canvas, self.ui

        self._dot_photos = {
            THEME['success']: ui.photo(glow_image(S(26), THEME['success'], 80)),
            THEME['warn']: ui.photo(glow_image(S(26), THEME['warn'], 80)),
            THEME['dim']: ui.photo(glow_image(S(26), THEME['dim'], 55)),
        }

        c.create_image(S(48), S(53), anchor='center',
                       image=ui.photo(glow_image(S(96), '#8FB6EA', 35)))
        draw_app_logo(c, ui, self.base_dir, 24, 30, 46, 14)

        title = draw_text(c, 84, 32, 'DiPlay 安装工具箱', 19, THEME['text'], bold=True)
        # 右键标题可调整界面缩放（小屏笔记本用）
        c.tag_bind(title, '<Button-3>', self._show_zoom_menu)

        bbox = c.bbox(title)
        chip_font = ui.font(7.8, True)
        chip_w = chip_font.measure('v4.1') + S(18)
        chip_h = S(22)
        chip_x = bbox[2] + S(10)
        chip_y = bbox[1] + (bbox[3] - bbox[1] - chip_h) // 2
        img = rounded_image(chip_w, chip_h, S(11), fill='#EAF2FF', border='#CFE0F8')
        c.create_image(chip_x, chip_y, anchor='nw', image=ui.photo(img))
        draw_text(c, (chip_x + chip_w / 2) / max(1, _SCALE),
                  (chip_y + chip_h / 2) / max(1, _SCALE),
                  'v4.1', 7.8, THEME['accent'], bold=True, anchor='center')

        # 状态胶囊
        paste_round(c, ui, 860, 36, 140, 34, 17,
                    fill='#FFFFFF', border='#DFE9F6')
        self._status_glow_item = c.create_image(S(878), S(53), anchor='center',
                                                image=self._dot_photos[THEME['dim']])
        self._status_dot = c.create_oval(S(874.5), S(49.5), S(881.5), S(56.5),
                                         fill=THEME['dim'], outline='')
        self._status_text = draw_text(c, 890, 53, '检测中…', 8.8, THEME['dim'], anchor='w')

        c.create_line(S(24), S(100), S(1000), S(100), fill=THEME['line'])

    def _draw_left_panel(self):
        c, ui = self.canvas, self.ui
        paste_card(c, ui, 24, 118, 616, 658, 18)

        # 5 个页签
        self.tab_guide = UIButton(ui, S(44), S(134), S(84), S(36), '操作指南',
                                  command=lambda: self.switch_tab('guide'),
                                  style='tab_on', font_pt=8.6, bold=True, radius=S(10))
        self.tab_install = UIButton(ui, S(136), S(134), S(84), S(36), '直装应用',
                                    command=lambda: self.switch_tab('install'),
                                    style='tab_off', font_pt=8.6, bold=True, radius=S(10))
        self.tab_sign = UIButton(ui, S(228), S(134), S(84), S(36), 'APK 签名',
                                 command=lambda: self.switch_tab('sign'),
                                 style='tab_off', font_pt=8.6, bold=True, radius=S(10))
        self.tab_terminal = UIButton(ui, S(320), S(134), S(84), S(36), 'ADB 终端',
                                     command=lambda: self.switch_tab('terminal'),
                                     style='tab_off', font_pt=8.6, bold=True, radius=S(10))
        self.tab_log = UIButton(ui, S(412), S(134), S(84), S(36), '运行日志',
                                command=lambda: self.switch_tab('log'),
                                style='tab_off', font_pt=8.6, bold=True, radius=S(10))
        self.clear_btn = UIButton(ui, S(588), S(136), S(44), S(30), '清空',
                                   command=self.clear_log, style='ghost',
                                   icon=None, font_pt=8.3, radius=S(9), visible=False)

        # 控制台底板
        paste_round(c, ui, 44, 186, 576, 562, 16, fill=THEME['inner'],
                    border=THEME['inner_border'])

        self.guide_frame, self.guide_text = self._make_console_text()
        self.log_frame, self.log_text = self._make_console_text()
        self.install_frame = self._make_install_frame()
        self.sign_frame = self._make_sign_frame()
        self.terminal_frame = self._make_terminal_frame()
        self._guide_window = c.create_window(S(60), S(202), anchor='nw',
                                             width=S(self.GUIDE_W), height=S(498),
                                             window=self.guide_frame)
        self._log_window = c.create_window(S(60), S(202), anchor='nw',
                                           width=S(544), height=S(498),
                                           window=self.log_frame)
        self._install_window = c.create_window(S(60), S(202), anchor='nw',
                                               width=S(544), height=S(498),
                                               window=self.install_frame)
        self._sign_window = c.create_window(S(60), S(202), anchor='nw',
                                             width=S(544), height=S(498),
                                             window=self.sign_frame)
        self._terminal_window = c.create_window(S(60), S(202), anchor='nw',
                                                width=S(544), height=S(498),
                                                window=self.terminal_frame)
        for win in (self._log_window, self._install_window, self._sign_window,
                    self._terminal_window):
            c.itemconfigure(win, state='hidden')

        c.create_line(S(60), S(712), S(604), S(712), fill=THEME['line'])
        self._console_dot = c.create_oval(S(59), S(729), S(65), S(735),
                                          fill=THEME['success'], outline='')
        self._console_state = draw_text(c, 72, 732, '就绪', 8.3, THEME['success'], anchor='w')
        draw_text(c, 604, 732, '抖音：智能化小安', 7.8, THEME['dim'], anchor='e')

    def _draw_system_card(self):
        c, ui = self.canvas, self.ui
        paste_card(c, ui, 664, 118, 336, 82, 16)
        self._section_header(688, 136, '系统平台', 'STEP 01')

        # 5 个平台一行放不下 -> 自绘弹层选择，显示全名
        self.seg_system = UIButton(ui, S(688), S(150), S(288), S(32),
                                   self._system_label(),
                                   command=self._pick_system,
                                   style='seg_on' if self.system_var.get() else 'seg_off',
                                   font_pt=9.0, bold=True, radius=S(9))

    def _draw_device_card(self):
        c, ui = self.canvas, self.ui
        paste_card(c, ui, 664, 210, 336, 112, 16)
        self._section_header(688, 228, '设备连接', 'STEP 02', right=934)

        # 设备选择框 + 刷新按钮并排，避免下拉框占满整行显得空旷
        self.select_field = SelectField(self.canvas, S(182), S(36),
                                        THEME['card'], '未检测到设备',
                                        self.open_device_popup)
        c.create_window(S(688), S(252), anchor='nw', width=S(182), height=S(36),
                        window=self.select_field)

        self.refresh_btn = UIButton(ui, S(878), S(252), S(98), S(36), '刷新设备',
                                    command=self.refresh_devices, style='secondary',
                                    icon='refresh', icon_size=13, font_pt=9.3,
                                    radius=S(10))

        # 状态行：卡片底边 322，文字上移到 306 才不会被下边缘裁切
        self._device_dot = c.create_oval(S(691), S(303.5), S(697), S(309.5),
                                         fill=THEME['dim'], outline='')
        self._device_line = draw_text(c, 704, 306, '等待车机连接…', 8.6,
                                      THEME['dim'], anchor='w')

    def _draw_space_card(self):
        c, ui = self.canvas, self.ui
        paste_card(c, ui, 664, 332, 336, 106, 16)
        self._section_header(688, 350, '查看空间', 'STEP 03')

        self.storage_btn = UIButton(ui, S(688), S(366), S(288), S(36), '查看剩余空间',
                                    command=self.check_space, style='secondary',
                                    icon='gauge', icon_size=13, font_pt=9.3,
                                    radius=S(10))

        # 安装前必看：空间不足会让车机变卡甚至死机
        put_icon(c, ui, 694, 414, 11, 'info', THEME['warn'])
        draw_text(c, 706, 414, '必须运行；空间较小时不要装过多软件，容易死机',
                  7.6, '#A4610D', anchor='w')

    def _load_app_icon(self, name):
        """读取 assets_icons 下的真实应用图标（PIL Image），没有则返回 None。"""
        path = os.path.join(self.base_dir, 'assets_icons', name)
        if not os.path.isfile(path):
            return None
        try:
            return Image.open(path).convert('RGBA')
        except Exception:
            return None

    def _draw_feature_card(self):
        c, ui = self.canvas, self.ui
        paste_card(c, ui, 664, 448, 336, 328, 18)
        self._section_header(688, 466, '功能模块', 'STEP 04')

        # 三个功能入口
        entries = [
            dict(key='install', icon='download', name='直装应用', sub='本地 APK 直接装进车机',
                 tile='#E8F1FF', tile_border='#CFE1FF', icon_color='#2F6FED',
                 icon_tile='#DCE9FF', tab='install'),
            dict(key='sign', icon='shield', name='APK 签名', sub='本地 APK 重新签名',
                 tile='#EEEAFF', tile_border='#DDD5FF', icon_color='#7C5CFC',
                 icon_tile='#E4DEFF', tab='sign'),
            dict(key='terminal', icon='terminal', name='ADB 终端', sub='直接下 shell 命令',
                 tile='#E9F7F5', tile_border='#C6EAE5', icon_color='#0E9A94',
                 icon_tile='#D5F1EE', tab='terminal'),
        ]
        row_y = [482, 540, 598]
        for row, y in zip(entries, row_y):
            tile = TileButton(
                ui, S(688), S(y), S(288), S(52), row['name'], row['sub'],
                icon=row['icon'],
                command=lambda t=row['tab']: self.switch_tab(t),
                tile=row['tile'], tile_border=row['tile_border'],
                icon_color=row['icon_color'], icon_tile=row['icon_tile'],
                icon_image=row.get('image'))
            row['tile'] = tile
        self._feature_rows = entries
        self._feature_lock_items = []

    def _section_header(self, x, cy, title, hint=None, right=976):
        c, ui = self.canvas, self.ui
        paste_round(c, ui, x, cy - 7, 3, 14, 1.5,
                    top=THEME['accent'], bottom=THEME['accent2'])
        draw_text(c, x + 11, cy, title, 10.3, THEME['text'], bold=True, anchor='w')
        if hint:
            draw_text(c, right, cy, hint, 7.8, THEME['dim'], anchor='e')

    def _make_console_text(self):
        frame = tk.Frame(self.canvas, bg=THEME['inner'], bd=0, highlightthickness=0)
        text = tk.Text(
            frame, wrap='char', font=F(9.3), bg=THEME['inner'],
            fg='#3B4C63', insertbackground=THEME['accent'], relief='flat',
            bd=0, highlightthickness=0, padx=S(10), pady=S(8),
            selectbackground='#CFE3FF', selectforeground='#173A60')
        sb = SlimScrollbar(frame, text, THEME['inner'], width=S(6))
        sb.pack(side='right', fill='y', padx=(0, S(5)), pady=S(10))
        text.pack(side='left', fill='both', expand=True)
        return frame, text

    # ---------- 与手机版工具箱对齐的三个新页面 ----------
    def _mk_btn(self, parent, text, command, primary=False, font_pt=9.0):
        """统一的扁平按钮（原生 Tk 控件，配色跟画布主题一致）。"""
        bg = THEME['accent'] if primary else '#FFFFFF'
        fg = '#FFFFFF' if primary else THEME['accent']
        return tk.Button(
            parent, text=text, command=command, bg=bg, fg=fg,
            activebackground=THEME['accent2'] if primary else '#E7F0FF',
            activeforeground=fg, relief='flat', bd=0, highlightthickness=0,
            font=F(font_pt, True), cursor='hand2', padx=S(12), pady=S(5))

    def _mk_entry(self, parent, textvariable=None, width=24):
        entry = tk.Entry(
            parent, textvariable=textvariable, bg='#FFFFFF', fg=THEME['text'],
            relief='flat', bd=0, highlightthickness=1,
            highlightbackground='#DCE7F5', highlightcolor=THEME['accent'],
            font=F(9.0, False, 'Consolas'), insertbackground=THEME['accent'],
            width=width)
        return entry

    def _make_install_frame(self):
        """直装页：选本地 APK → 解析 → 安装 → 启动，外加无线 ADB。"""
        inner = THEME['inner']
        frame = tk.Frame(self.canvas, bg=inner, bd=0, highlightthickness=0)
        pad = tk.Frame(frame, bg=inner)
        pad.pack(fill='both', expand=True, padx=S(14), pady=S(12))

        head = tk.Frame(pad, bg=inner)
        head.pack(fill='x')
        tk.Label(head, text='直装应用', bg=inner,
                 fg=THEME['text'], font=F(10.0, True)).pack(side='left')
        self._mk_btn(head, '浏览 APK…', self.pick_local_apk).pack(side='right')

        tk.Label(pad, text='把电脑上的 APK 直接装进车机，可查看包名版本并启动。',
                 bg=inner, fg=THEME['dim'], font=F(8.2), anchor='w').pack(
                     fill='x', pady=(S(4), 0))

        self.install_file_label = tk.Label(
            pad, text='尚未选择安装包', bg=inner, fg=THEME['muted'],
            font=F(8.6), anchor='w')
        self.install_file_label.pack(fill='x', pady=(S(10), S(3)))

        self.install_info_label = tk.Label(
            pad, text='包名 -\n版本 -', bg=inner, fg=THEME['dim'],
            font=F(8.8, False, 'Consolas'), anchor='w', justify='left')
        self.install_info_label.pack(fill='x')

        row = tk.Frame(pad, bg=inner)
        row.pack(fill='x', pady=(S(12), 0))
        self._mk_btn(row, '安装到车机', self.install_local_apk,
                     primary=True).pack(side='left')
        self._mk_launch_btn(row).pack(side='left', padx=(S(8), 0))

        tk.Frame(pad, bg=THEME['line'], height=1).pack(
            fill='x', pady=(S(16), S(12)))

        # 无线 ADB：IP 与端口分成两个输入框
        wifi_head = tk.Frame(pad, bg=inner)
        wifi_head.pack(fill='x')
        tk.Label(wifi_head, text='无线 ADB', bg=inner, fg=THEME['text'],
                 font=F(9.8, True)).pack(side='left')
        tk.Label(wifi_head, text='车机与电脑需在同一网络', bg=inner,
                 fg=THEME['dim'], font=F(8.0)).pack(side='right')

        wifi_row = tk.Frame(pad, bg=inner)
        wifi_row.pack(fill='x', pady=(S(8), 0))
        self._wifi_ip_var = tk.StringVar(value='')
        self._wifi_port_var = tk.StringVar(value='5555')
        ip_box = tk.Frame(wifi_row, bg=inner)
        ip_box.pack(side='left', fill='x', expand=True)
        tk.Label(ip_box, text='IP', bg=inner, fg=THEME['muted'],
                 font=F(8.0)).pack(side='left', padx=(0, S(6)))
        self._wifi_ip_entry = self._mk_entry(ip_box, self._wifi_ip_var)
        self._wifi_ip_entry.pack(side='left', fill='x', expand=True, ipady=S(4))
        tk.Label(wifi_row, text='端口', bg=inner, fg=THEME['muted'],
                 font=F(8.0)).pack(side='left', padx=(S(12), S(6)))
        self._wifi_port_entry = self._mk_entry(wifi_row, self._wifi_port_var,
                                               width=7)
        self._wifi_port_entry.pack(side='left', ipady=S(4))
        self._mk_btn(wifi_row, '连接', self.connect_wifi_adb).pack(
            side='left', padx=(S(10), 0))
        self._mk_btn(wifi_row, 'USB 下发', self.enable_wifi_adb_via_usb).pack(
            side='left', padx=(S(8), 0))

        tk.Label(
            pad, text='「USB 下发」逐级尝试 tcpip/setprop/无线调试开关/持久属性，并用 ADB 握手验证；\n'
                      '成功后自动连接并回填 IP 与端口，失败时日志输出每步回执。',
            bg=inner, fg=THEME['dim'], font=F(8.2), anchor='w',
            justify='left').pack(anchor='w', pady=(S(8), 0))
        return frame

    # ---------- 签名页 ----------
    # 签名来源二选一（与用户要求一致）：
    #   ① 平台固定密钥 —— 复用工具箱里五个平台的签名文件，签出的包带对应
    #      平台证书；注意：自建证书与官方证书指纹不同，**不能覆盖安装**官方包，
    #      需先卸载旧包再装；
    #   ② 临时密钥 —— 与安卓版手机工具箱同款逻辑：
    #      即时生成 RSA 2048 并注入序列号，密钥只在内存中存在。
    SIGN_PLATFORMS = (
        ('wt', '梧桐', 'ddb66eefd98476f3', 'wt'),
        ('fy', '飞鱼', 'd42599c0446bdafc', 'fy'),
        ('cs75p', '一代CS75P', '91ee0710f45b5e2e', 'cs75p'),
        ('unit', 'UNI-T基础款', 'adf2a6e17d73b1e4', 'unit-t'),
        ('55p', 'CS55PLUS蓝鲸版', '9eb35d3cdd129f1c', '55p'),
    )

    def _make_sign_frame(self):
        """签名页：选 APK → 选密钥来源与平台 → 重签 → 可直接装到车机。"""
        inner = THEME['inner']
        frame = tk.Frame(self.canvas, bg=inner, bd=0, highlightthickness=0)
        pad = tk.Frame(frame, bg=inner)
        pad.pack(fill='both', expand=True, padx=S(14), pady=S(12))

        head = tk.Frame(pad, bg=inner)
        head.pack(fill='x')
        tk.Label(head, text='APK 签名', bg=inner, fg=THEME['text'],
                 font=F(10.0, True)).pack(side='left')
        self._mk_btn(head, '浏览 APK…', self.pick_sign_apk).pack(side='right')

        tk.Label(pad, text='给 APK 重新签名；证书与官方包不同，装前需先卸载旧包。',
                 bg=inner, fg=THEME['dim'], font=F(8.2), anchor='w').pack(
                     fill='x', pady=(S(4), 0))

        self.sign_file_label = tk.Label(
            pad, text='尚未选择安装包', bg=inner, fg=THEME['muted'],
            font=F(8.6), anchor='w')
        self.sign_file_label.pack(fill='x', pady=(S(10), S(2)))

        self.sign_info_label = tk.Label(
            pad, text='包名 -\n版本 -', bg=inner, fg=THEME['dim'],
            font=F(8.8, False, 'Consolas'), anchor='w', justify='left')
        self.sign_info_label.pack(fill='x')

        tk.Frame(pad, bg=THEME['line'], height=1).pack(
            fill='x', pady=(S(10), S(9)))

        # 密钥来源
        tk.Label(pad, text='签名来源', bg=inner, fg=THEME['text'],
                 font=F(9.8, True)).pack(anchor='w')
        self._sign_source = tk.StringVar(value='platform')
        src_row = tk.Frame(pad, bg=inner)
        src_row.pack(fill='x', pady=(S(7), 0))
        for text, value in (('平台固定签名', 'platform'), ('自定义签名', 'custom')):
            rb = FlatRadio(src_row, text, self._sign_source, value,
                           on_change=self._on_sign_source_changed,
                           bg=inner, fg=THEME['text'], font_pt=8.8)
            rb.pack(side='left', padx=(0, S(16)))

        # 平台固定签名 -> 选平台；自定义签名 -> 填自定义序列号
        tk.Label(pad, text='签名平台', bg=inner, fg=THEME['text'],
                 font=F(9.8, True)).pack(anchor='w', pady=(S(12), 0))

        self.sign_platform_box = tk.Frame(pad, bg=inner)
        self.sign_platform_box.pack(fill='x')

        self._sign_platform = tk.StringVar(value=self.SIGN_PLATFORMS[0][0])
        for pid, pname, _serial, _dir in self.SIGN_PLATFORMS:
            rb = FlatRadio(self.sign_platform_box, pname, self._sign_platform, pid,
                           on_change=self._on_sign_platform_changed,
                           bg=inner, fg=THEME['text'], font_pt=8.5)
            rb.pack(side='left', padx=(0, S(12)))

        # 自定义签名：手填证书序列号
        self.sign_custom_box = tk.Frame(pad, bg=inner)
        self.sign_custom_var = tk.StringVar(value='')
        self._mk_entry(self.sign_custom_box, self.sign_custom_var,
                       width=26).pack(side='left', fill='x', expand=True,
                                      ipady=S(4))
        tk.Label(self.sign_custom_box, text='十六进制证书序列号',
                 bg=inner, fg=THEME['dim'], font=F(8.0)).pack(
                     side='left', padx=(S(8), 0))

        tk.Frame(pad, bg=THEME['line'], height=1).pack(
            fill='x', pady=(S(12), S(10)))

        act_row = tk.Frame(pad, bg=inner)
        act_row.pack(fill='x')
        self._mk_btn(act_row, '开始签名', self.start_sign, primary=True).pack(side='left')
        self._mk_btn(act_row, '签名并安装', self.sign_and_install).pack(
            side='left', padx=(S(8), 0))
        self._mk_launch_btn(act_row).pack(side='left', padx=(S(8), 0))

        self.sign_result_label = tk.Label(
            pad, text='', bg=inner, fg=THEME['muted'], font=F(8.4),
            anchor='w', justify='left')
        self.sign_result_label.pack(fill='x', pady=(S(9), 0))

        self._on_sign_source_changed()
        return frame

    def _make_license_bar(self, parent, feature):
        """授权状态条：云端商店的授权状态**常驻可见**，不再随授权隐藏。

        未激活：米黄底 + 橙点 +「可查看，安装需授权激活」+「去激活」按钮；
        已激活：浅绿底 + 绿点 +「已授权，可直接下载安装」。
        """
        bar = tk.Frame(parent, bg='#FFF8EC', highlightthickness=0, bd=0)
        self._license_bar_feature = feature
        dot = tk.Canvas(bar, width=S(12), height=S(12), bg='#FFF8EC',
                        highlightthickness=0, bd=0)
        dot.pack(side='left', padx=(S(10), 0), pady=S(8))
        dot.create_oval(S(2), S(2), S(10), S(10), fill='#F0A93A', outline='')
        self._license_bar_dot = dot
        self._license_bar_label = tk.Label(
            bar, text='', bg='#FFF8EC', fg='#8A5A0B', font=F(8.4, True),
            anchor='w')
        self._license_bar_label.pack(side='left', padx=(S(7), 0))
        self._license_bar_btn = self._mk_btn(
            bar, '去激活', lambda: self._request_activation('cloud'),
            primary=True, font_pt=8.2)
        self._license_bar_btn.pack(side='right', padx=(S(8), S(8)))
        return bar

    def _update_cloud_license_bar(self):
        """刷新云端商店页的授权状态条（未激活 / 已激活两套配色）。"""
        bar = getattr(self, 'cloud_license_bar', None)
        if bar is None:
            return
        feature = getattr(self, '_license_bar_feature', '云端商店')
        dot = getattr(self, '_license_bar_dot', None)
        label = getattr(self, '_license_bar_label', None)
        btn = getattr(self, '_license_bar_btn', None)
        if self._licensed:
            bg, fg, dot_color = '#EDF8F1', '#1E7A45', '#35A46B'
            if getattr(self, '_license_source', '') == 'cache':
                text = '「%s」已授权（离线缓存，联网后复验）' % feature
            else:
                text = '「%s」已授权，可直接下载安装' % feature
        else:
            bg, fg, dot_color = '#FFF8EC', '#8A5A0B', '#F0A93A'
            text = '「%s」可查看，安装需授权激活' % feature
        for w in (bar, dot, label):
            try:
                w.configure(bg=bg)
            except Exception:
                pass
        try:
            label.configure(text=text, fg=fg)
        except Exception:
            pass
        try:
            dot.delete('all')
            dot.create_oval(S(2), S(2), S(10), S(10), fill=dot_color, outline='')
        except Exception:
            pass
        try:
            if self._licensed:
                btn.pack_forget()
            else:
                btn.pack(side='right', padx=(S(8), S(8)))
        except Exception:
            pass

    def _make_cloud_frame(self):
        """云端商店页：拉取签名清单 → 按分类浏览 → 下载安装。

        清单不用一行文字的 Listbox（太抽象），改成自绘卡片列表：
        每张卡片有名称、分类标签、版本、大小和一行说明。
        """
        inner = THEME['inner']
        frame = tk.Frame(self.canvas, bg=inner, bd=0, highlightthickness=0)
        pad = tk.Frame(frame, bg=inner)
        pad.pack(fill='both', expand=True, padx=S(14), pady=S(12))

        head = tk.Frame(pad, bg=inner)
        head.pack(fill='x')
        tk.Label(head, text='云端商店', bg=inner, fg=THEME['text'],
                 font=F(10.0, True)).pack(side='left')
        self._mk_btn(head, '刷新清单', self.refresh_cloud_list).pack(side='right')

        tk.Label(pad, text='在线拉取应用清单，按分类浏览后下载安装（需要联网；先在右侧选车型平台）。',
                 bg=inner, fg=THEME['dim'], font=F(8.2), anchor='w').pack(
                     fill='x', pady=(S(4), 0))

        # 授权状态条（常驻显示：未激活橙底 + 去激活 / 已激活绿底）
        self.cloud_license_bar = self._make_license_bar(pad, '云端商店')
        self.cloud_license_bar.pack(fill='x', pady=(S(8), 0))
        self._update_cloud_license_bar()

        self.cloud_status = tk.Label(
            pad, text='需要联网：清单与安装包都来自云端', bg=inner,
            fg=THEME['muted'], font=F(8.5), anchor='w')
        self.cloud_status.pack(fill='x', pady=(S(8), S(6)))

        # 分类筛选
        self.cloud_filter_row = tk.Frame(pad, bg=inner)
        self.cloud_filter_row.pack(fill='x', pady=(0, S(6)))
        self.cloud_filter_var = tk.StringVar(value='全部')
        self._cloud_filter = None

        # 卡片列表容器（Canvas 自绘，可滚动）
        list_wrap = tk.Frame(pad, bg=inner)
        list_wrap.pack(fill='both', expand=True)
        self.cloud_canvas = tk.Canvas(
            list_wrap, bg='#F7FAFE', relief='flat', bd=0,
            highlightthickness=1, highlightbackground='#DCE7F5')
        self.cloud_scroll = CanvasScrollbar(list_wrap, self.cloud_canvas, inner,
                                            width=S(6))
        self.cloud_scroll.pack(side='right', fill='y', padx=(0, S(4)))
        self.cloud_canvas.pack(side='left', fill='both', expand=True)
        self.cloud_canvas.bind('<Configure>', self._on_cloud_resize)
        # 滚轮滚动
        self.cloud_canvas.bind('<MouseWheel>', self._on_cloud_wheel)

        row = tk.Frame(pad, bg=inner)
        row.pack(fill='x', pady=(S(8), 0))
        self._mk_btn(row, '下载并安装选中应用', self.install_cloud_app,
                     primary=True).pack(side='left')
        self._mk_btn(row, '安装 DiPlay 商店', self.install_cloud_store).pack(
            side='left', padx=(S(8), 0))
        self._mk_launch_btn(row).pack(side='left', padx=(S(8), 0))
        return frame

    # ---------- 云端商店卡片列表 ----------
    CLOUD_CARD_H = 52
    CLOUD_CARD_GAP = 6

    def _on_cloud_resize(self, event=None):
        self._render_cloud_cards()

    def _on_cloud_wheel(self, event):
        try:
            self.cloud_canvas.yview_scroll(-1 * (event.delta // 120), 'units')
            self._sync_cloud_scroll()
        except Exception:
            pass
        return 'break'

    def _cloud_visible_items(self):
        items = getattr(self, '_cloud_items', None) or []
        cat = self.cloud_filter_var.get() if hasattr(self, 'cloud_filter_var') else '全部'
        if not cat or cat == '全部':
            return items
        return [it for it in items if (it.get('category') or '其它') == cat]

    def _render_cloud_cards(self):
        """把云端清单渲染成自绘卡片列表。"""
        cv = getattr(self, 'cloud_canvas', None)
        if cv is None:
            return
        cv.delete('all')
        items = self._cloud_visible_items()
        if not items:
            msg = '还没有清单' if not getattr(self, '_cloud_items', None) \
                else '该分类下暂无应用'
            cv.create_text(cv.winfo_width() / 2, 40, text=msg,
                           fill=THEME['dim'], font=F(9.0))
            return

        width = max(200, cv.winfo_width() - 4)
        h = self.CLOUD_CARD_H
        gap = self.CLOUD_CARD_GAP
        total = len(items) * (h + gap)

        self._cloud_card_hits = []
        for i, item in enumerate(items):
            y = i * (h + gap)
            sel = (getattr(self, '_cloud_selected', None) == i)
            fill = '#EAF3FF' if sel else '#FFFFFF'
            border = '#9CC4F5' if sel else '#E3EBF5'
            img = rounded_image(width, h, S(10), fill=fill, border=border)
            cv.create_image(0, y, anchor='nw', image=self._cloud_ui_photo(img))

            # 分类标签
            cat = item.get('category') or '其它'
            tag_w = S(7) + len(cat) * S(8)
            tag = rounded_image(tag_w, S(15), S(7), fill='#E7F0FE')
            cv.create_image(S(12), y + S(9), anchor='nw', image=self._cloud_ui_photo(tag))
            cv.create_text(S(12) + tag_w / 2, y + S(16), text=cat,
                           fill='#2F6FED', font=F(7.4, True))

            # 名称
            cv.create_text(S(12) + tag_w + S(8), y + S(16), anchor='w',
                           text=item['title'], fill='#1F2C42', font=F(9.0, True))

            # 版本 + 大小
            meta = []
            if item.get('version'):
                meta.append(item['version'])
            if item.get('size'):
                meta.append('%.1f MB' % (item['size'] / 1024 / 1024))
            if meta:
                cv.create_text(width - S(12), y + S(16), anchor='e',
                               text='  ·  '.join(meta), fill=THEME['dim'],
                               font=F(7.8, False, 'Consolas'))

            # 说明
            desc = item.get('desc') or ''
            if desc:
                cv.create_text(S(12), y + S(35), anchor='w', text=desc,
                               fill=THEME['muted'], font=F(8.0),
                               width=width - S(24))

            self._cloud_card_hits.append((y, h, width))

        cv.configure(scrollregion=(0, 0, width, total))

        # 点击热区
        for i, (y, hh, ww) in enumerate(self._cloud_card_hits):
            tag = 'c%d' % i
            cv.create_rectangle(0, y, ww, y + hh, fill='', outline='', tags=tag)
            cv.tag_bind(tag, '<Button-1>',
                        lambda e, idx=i: self._select_cloud_item(idx))

        # 内容变了，滚动条要重新算滑块位置
        self._sync_cloud_scroll()

    def _sync_cloud_scroll(self):
        """让滚动条跟着内容高度重新定位。"""
        sb = getattr(self, 'cloud_scroll', None)
        if sb is not None:
            try:
                sb._sync_from_target()
            except Exception:
                pass

    def _cloud_ui_photo(self, img):
        ui = getattr(self, '_cloud_ui', None)
        if ui is None:
            ui = self.ui
        return ui.photo(img)

    def _select_cloud_item(self, index):
        items = self._cloud_visible_items()
        if index < 0 or index >= len(items):
            return
        self._cloud_selected = index
        self._render_cloud_cards()

    def _refresh_cloud_filters(self, items):
        """按分类重建筛选按钮。"""
        row = getattr(self, 'cloud_filter_row', None)
        if row is None:
            return
        for child in row.winfo_children():
            child.destroy()
        cats = []
        for it in items:
            c = it.get('category') or '其它'
            if c not in cats:
                cats.append(c)
        cats.sort()
        self._cloud_categories = ['全部'] + cats
        current = self.cloud_filter_var.get()
        if current not in self._cloud_categories:
            current = '全部'
            self.cloud_filter_var.set('全部')
        for cat in self._cloud_categories:
            rb = FlatRadio(row, cat, self.cloud_filter_var, cat,
                           on_change=self._on_cloud_filter_changed,
                           bg=THEME['inner'], fg=THEME['text'], font_pt=8.2)
            rb.pack(side='left', padx=(0, S(10)))

    def _on_cloud_filter_changed(self):
        self._cloud_selected = None
        self._render_cloud_cards()

    def _make_store_frame(self):
        """DiPlay 商店页：商店介绍 + 能力清单 + 一键安装。"""
        inner = THEME['inner']
        frame = tk.Frame(self.canvas, bg=inner, bd=0, highlightthickness=0)
        pad = tk.Frame(frame, bg=inner)
        pad.pack(fill='both', expand=True, padx=S(14), pady=S(12))

        # 底部先占位：按钮行与激活说明都贴底固定。
        # 原因：Tk 的 pack 在容器空间不足时会压缩「后 pack」的控件，
        # 之前按钮排在最后，被压成 17px（云端页同款按钮是 35px）。
        btn_row = tk.Frame(pad, bg=inner)
        btn_row.pack(side='bottom', fill='x', pady=(S(10), 0))
        self._mk_btn(btn_row, '安装 DiPlay 商店', self.install_store_app,
                     primary=True).pack(side='left')
        self._mk_btn(btn_row, '去云端商店看应用', self.goto_cloud_store).pack(
            side='left', padx=(S(8), 0))
        self._mk_launch_btn(btn_row).pack(side='left', padx=(S(8), 0))

        # 激活说明：工具箱装机免费，但车机端那个商店本身要激活（不写价格）
        price = tk.Frame(pad, bg='#FFF8EC', highlightthickness=0, bd=0)
        price.pack(side='bottom', fill='x', pady=(S(8), 0))
        price_row = tk.Frame(price, bg='#FFF8EC')
        price_row.pack(fill='x', padx=S(10), pady=S(7))
        tk.Label(price_row, text='激活说明', bg='#FFF8EC', fg='#8A5A0B',
                 font=F(8.4, True)).pack(side='left', anchor='n')
        tk.Label(price_row,
                 text='安装到车机免费；装进车机的商店本身需要激活才能下载应用。',
                 bg='#FFF8EC', fg='#8A5A0B', font=F(8.2), anchor='w',
                 justify='left', wraplength=S(372)).pack(
                     side='left', padx=(S(8), 0))

        # 顶部：真实应用图标 + 名称 + 版本
        head = tk.Frame(pad, bg=inner)
        head.pack(fill='x')
        icon_path = os.path.join(self.base_dir, 'assets_icons', 'DiPlayStore.png')
        if os.path.isfile(icon_path):
            try:
                photo = ImageTk.PhotoImage(
                    Image.open(icon_path).convert('RGBA').resize((S(46), S(46)), RESAMPLE),
                    master=self.canvas)
                self._store_icon_ref = photo
                tk.Label(head, image=photo, bg=inner, bd=0,
                         highlightthickness=0).pack(side='left')
            except Exception:
                pass
        title_box = tk.Frame(head, bg=inner)
        title_box.pack(side='left', fill='x', expand=True, padx=(S(12), 0))
        tk.Label(title_box, text='DiPlay 应用商店', bg=inner, fg=THEME['text'],
                 font=F(11.0, True), anchor='w').pack(anchor='w')
        self.store_version_label = tk.Label(
            title_box, text='版本 2.0.11 · 包名 com.diplay.store', bg=inner,
            fg=THEME['dim'], font=F(8.0, False, 'Consolas'), anchor='w')
        self.store_version_label.pack(anchor='w', pady=(S(2), 0))
        # 安装入口只保留页脚那一处（原顶部「安装到车机」与页脚「安装 DiPlay 商店」
        # 是同一个 install_store_app，重复了，按用户要求去掉头部这个）。

        tk.Frame(pad, bg=THEME['line'], height=1).pack(
            fill='x', pady=(S(12), S(10)))

        tk.Label(pad, text='辅助功能 · FEATURES', bg=inner, fg=THEME['warn'],
                 font=F(8.4, True)).pack(anchor='w')

        feats = [
            ('close', '部分车型支持卸载',
             '部分车型（三代逸动 / 逸达 / A05、二代 CS75PLUS 等）'
             '可通过卸载辅助解除卸载限制。'),
            ('phone', '悬浮球辅助显示，支持开机自启动',
             '有些车机桌面不显示应用图标，可以使用悬浮球辅助显示，\n'
             '并支持开机自启动。'),
            ('refresh', '应用更新时可覆盖安装',
             '车机上已装的应用有新版本时，商店会提示更新，可直接覆盖安装，'
             '无需先卸载旧版，配置和数据都会保留。'),
        ]
        for icon, title, desc in feats:
            item = tk.Frame(pad, bg=inner)
            item.pack(fill='x', pady=(S(9), 0))
            # 标题行：小圆点 + 标题
            head_row = tk.Frame(item, bg=inner)
            head_row.pack(fill='x')
            dot = tk.Canvas(head_row, width=S(10), height=S(10), bg=inner,
                            highlightthickness=0, bd=0)
            dot.pack(side='left', anchor='n', pady=(S(3), 0))
            dot.create_oval(S(2), S(2), S(8), S(8), fill='#F0A93A', outline='')
            tk.Label(head_row, text=title, bg=inner, fg=THEME['text'],
                     font=F(9.0, True), anchor='w').pack(side='left',
                                                         padx=(S(4), 0))
            # 说明：单独一行，缩进对齐标题
            tk.Label(item, text=desc, bg=inner, fg=THEME['muted'],
                     font=F(8.2), anchor='w', justify='left',
                     wraplength=S(400)).pack(fill='x', padx=(S(14), 0),
                                             pady=(S(2), 0))

        tk.Frame(pad, bg=THEME['line'], height=1).pack(
            fill='x', pady=(S(12), S(9)))

        self.store_status_label = tk.Label(
            pad,
            text='商店内含投屏、互联、音乐、导航等应用，在车机端点开即可安装。',
            bg=inner, fg=THEME['muted'], font=F(8.2), anchor='w',
            justify='left')
        self.store_status_label.pack(fill='x')

        # 按钮行与激活说明已在方法开头贴底创建，这里不再重复。
        return frame

    def goto_cloud_store(self):
        self.switch_tab('cloud')
        if not getattr(self, '_cloud_items', None):
            self.refresh_cloud_list()

    def install_store_app(self):
        """云端商店安装入口（已停用）。"""
        messagebox.showinfo('提示', '该功能暂不可用。')

    def _make_terminal_frame(self):
        """终端页：直接下 adb shell 命令。"""
        inner = THEME['inner']
        frame = tk.Frame(self.canvas, bg=inner, bd=0, highlightthickness=0)
        pad = tk.Frame(frame, bg=inner)
        pad.pack(fill='both', expand=True, padx=S(14), pady=S(12))

        head = tk.Frame(pad, bg=inner)
        head.pack(fill='x')
        tk.Label(head, text='ADB 终端', bg=inner, fg=THEME['text'],
                 font=F(10.0, True)).pack(side='left')
        self._mk_btn(head, '导出应用', self.export_map_music_apps).pack(
            side='right')
        tk.Label(head, text='直接对车机执行 shell 命令', bg=inner,
                 fg=THEME['dim'], font=F(8.0)).pack(side='right', padx=(0, S(12)))

        # 底部两行**先 pack**（side='bottom'）：Tk 的 pack 按 pack 顺序分配空间，
        # expand=True 的输出框如果先 pack 会把输入行和快捷键行压扁、裁切。
        chips = tk.Frame(pad, bg=inner)
        chips.pack(side='bottom', fill='x', pady=(S(8), 0))
        for cmd in ('pm list packages', 'df -h', 'ls /sdcard',
                    'dumpsys window', 'ip addr'):
            self._mk_btn(chips, cmd, lambda c=cmd: self.run_terminal_command(c),
                         font_pt=8.2).pack(side='left', padx=(0, S(6)))

        cmd_row = tk.Frame(pad, bg=inner)
        cmd_row.pack(side='bottom', fill='x', pady=(S(10), 0))
        self._term_var = tk.StringVar()
        self._term_entry = self._mk_entry(cmd_row, self._term_var, width=40)
        self._term_entry.pack(side='left', fill='x', expand=True, ipady=S(4))
        self._term_entry.bind('<Return>', lambda e: self.send_terminal_command())
        self._mk_btn(cmd_row, '发送', self.send_terminal_command,
                     primary=True).pack(side='left', padx=(S(8), 0))

        # 输出区最后 pack，拿到剩下的全部空间
        out_wrap = tk.Frame(pad, bg=inner)
        out_wrap.pack(fill='both', expand=True, pady=(S(8), 0))
        self.terminal_text = tk.Text(
            out_wrap, wrap='none', font=F(9.0, False, 'Consolas'), bg='#FFFFFF',
            fg='#3B4C63', insertbackground=THEME['accent'], relief='flat',
            bd=0, highlightthickness=1, highlightbackground='#DCE7F5',
            selectbackground='#CFE3FF', selectforeground='#173A60',
            padx=S(8), pady=S(6))
        SlimScrollbar(out_wrap, self.terminal_text, inner,
                      width=S(6)).pack(side='right', fill='y', padx=(0, S(4)))
        self.terminal_text.pack(side='left', fill='both', expand=True)
        self.terminal_text.configure(state='disabled')
        return frame

    # ---------- 引导与日志 ----------
    def _build_guide(self):
        w = self.guide_text
        w.configure(state='normal')
        w.delete('1.0', 'end')

        # 每种正文的样式：(前景色, 字体, 段前距, 段后距, 左缩进)
        base_style = {
            'intro': (THEME['muted'], F(9.2), S(7), S(7), S(2)),
            'step': ('#3A4C63', F(9.3), S(0), S(0), S(2)),
            'model': ('#3A4C63', F(9.3), S(8), S(0), S(2)),
            'item': ('#3A4C63', F(9.3), S(7), S(0), S(2)),
            'note': ('#A4610D', F(9.3, True), S(10), S(2), S(2)),
        }
        for base, (fg, fnt, sp1, sp3, lm) in base_style.items():
            w.tag_configure(base, foreground=fg, font=fnt, spacing1=sp1,
                            spacing3=sp3, lmargin1=lm, lmargin2=lm)
        w.tag_configure('num', foreground=THEME['accent'],
                        font=F(9.3, True, 'Consolas'), spacing1=S(7))
        w.tag_configure('section', foreground=THEME['warn'], font=F(8.6, True),
                        spacing1=S(12), spacing3=S(3))

        # 正文可用宽度（像素）：控件宽 - 左右内边距 - 基础左缩进
        self._guide_content_w = self._guide_avail_width(w)
        # 「00   」前缀宽度 → 悬挂缩进（字号变了也自动适配）
        prefix_w = (self._guide_font(w, 'num').measure('00')
                    + self._guide_font(w, 'step').measure('   '))
        hang = S(2) + prefix_w
        self._guide_hang = hang
        w.tag_configure('step', lmargin2=hang)
        # 续行变体：折行后另起一段，段前/段后距要归零，否则行距忽大忽小
        for base, (fg, fnt, sp1, sp3, lm) in base_style.items():
            lm2 = hang if base == 'step' else lm
            w.tag_configure(base + '_cont', foreground=fg, font=fnt,
                            spacing1=0, spacing3=0,
                            lmargin1=lm2, lmargin2=lm2)
        # 高亮变体：完整复制 base_tag 的排版属性，只改颜色与字重。
        # 用标签元组 (base, hl) 时 Tk 取 lmargin 最大值，
        # 标签切换处会出现缩进跳变，所以这里给每个 base_tag 建专属变体。
        # 注意 tag_configure() 返回的是 (name, dbName, dbClass, default, value) 五元组，
        # 直接 **展开会被当成颜色名，必须取最后一项。
        for base in base_style:
            for src in (base, base + '_cont'):
                try:
                    raw = w.tag_configure(src)
                    opts = {}
                    for key, val in raw.items():
                        if isinstance(val, (tuple, list)) and val:
                            opts[key] = val[-1]
                    opts.pop('background', None)
                    opts.pop('lmargincolor', None)
                    opts['foreground'] = '#1F63C8'
                    opts['font'] = F(9.3, True)
                    w.tag_configure(src + '_hl', **opts)
                except Exception:
                    pass

        self._insert_block(w, '本工具箱用于常用车机应用的一键安装与启动，功能与手机版工具箱一致。',
                           'intro')
        w.insert('end', '\n', 'intro')
        self._insert_block(w, '连接车机后按以下步骤操作，过程与结果会实时输出到「运行日志」。',
                           'intro')
        w.insert('end', '\n', 'intro')

        w.insert('end', '操作步骤 · STEPS\n', 'section')
        steps = [
            '系统平台：点右侧「选择车型平台」，选与车机一致的系统（梧桐 / 飞鱼 / 一代CS75P / UNI-T基础款 / CS55PLUS蓝鲸版）。',
            '设备连接：车机开启「开发者选项 → USB 调试」，用数据线连电脑，点「刷新设备」。',
            '查看空间：先点「查看剩余空间」确认存储够用，空间过小容易卡顿甚至死机。',
            '功能模块：按需要选入口 —— 直装应用装本地 APK，APK 签名给安装包重签。',
        ]
        num = 1
        for text in steps:
            self._guide_step(w, num, text)
            num += 1

        w.insert('end', '页签 · TABS\n', 'section')
        tabs = [
            '操作指南：本页，说明与操作步骤。',
            '直装应用：选电脑上的 APK 直接装进车机，可查看包名版本；装完点「启动应用」直接拉起它；下方还能开无线 ADB。',
            'APK 签名：给安装包重新签名，可用工具箱内置的五平台固定签名文件，'
            '也可改成自定义序列号即时生成。',
            '支持本地 APK 直装与按车机平台重新签名，全程在电脑本地完成。',
            'ADB 终端：直接下 adb shell 命令，带常用命令快捷键。',
            '运行日志：所有安装、下载、连接、签名过程都记录在这里。',
        ]
        for text in tabs:
            self._insert_block(w, text, 'item')
            w.insert('end', '\n', 'item')
        self._insert_block(w, '小屏笔记本：窗口会自动适应屏幕；右键标题或 Ctrl + / Ctrl - 可调整界面大小，Ctrl 0 恢复自动。', 'item')

        w.insert('end', '各平台支持的车型 · MODELS\n', 'section')
        platforms = [
            '「梧桐」：2021-2022 款 UNI-T、二代 / 三代 CS75PLUS、CS55PLUS、23 款 CS85。',
            '「飞鱼」：UNI-K、UNI-V、二代 / 三代 CS55PLUS、锐程PLUS / 锐程CC、'
            '22-25 款逸动PLUS、22-23 款 CS75 蓝鲸版、22-23 款 CS35PLUS、逸达、启源 A05 / A06 / Q05。',
            '「一代CS75P」：仅一代 CS75PLUS。',
            '「UNI-T基础款」：仅 2020 款 UNI-T 及之前款型。',
            '「CS55PLUS蓝鲸版」：仅 CS55PLUS 蓝鲸版。',
        ]
        for text in platforms:
            self._insert_block(w, text, 'item')
            w.insert('end', '\n', 'item')

        w.insert('end', '桌面图标显示 · ICONS\n', 'section')
        models = [
            'UN-K（含IDD）、UNI-V（含IDD）、二代/三代CS55PLUS',
            '二代UNI-T、22款锐程CC、23款锐程PLUS、20-23款逸动PLUS',
            '二代/三代CS75PLUS、逸达/启源A05/A06/A07/Q05',
        ]
        for text in models:
            self._insert_block(w, text, 'model')
            w.insert('end', '\n', 'model')
        w.insert('end', '不支持的车型可安装悬浮球辅助使用。', 'note')
        w.insert('end', '\n', 'model')
        hover_steps = [
            '应用安装后在桌面不显示时，安装并启动「悬浮球」辅助。',
            '在车机设置中为小白球开启无障碍与悬浮窗权限。',
        ]
        for text in hover_steps:
            self._insert_block(w, text, 'item')
            w.insert('end', '\n', 'item')

        w.delete('end-2c')  # 去掉末尾多余空行
        w.configure(state='disabled')
        w.see('1.0')

    # ---------- 指南页智能折行 ----------
    # Tk 的 wrap='char' 只按字符宽度硬断，会把句末标点甩到下一行行首
    # （中文排版忌讳）。这里改成自己按像素宽度折行：先量每个字符的真实宽度，
    # 找断点时避开行首标点 / 行尾标点 / 英文单词中间。
    def _guide_font(self, w, tag):
        """取某个标签对应的字体对象（带缓存，避免反复创建）。"""
        cache = getattr(self, '_guide_fonts', None)
        if cache is None:
            cache = {}
            self._guide_fonts = cache
        f = cache.get(tag)
        if f is None:
            spec = F(9.3)
            try:
                raw = w.tag_configure(tag)
                for key, val in raw.items():
                    if key == 'font':
                        spec = (val[-1] if isinstance(val, (tuple, list)) and val
                                else val)
                        break
            except Exception:
                pass
            f = tkfont.Font(root=w, font=spec)
            cache[tag] = f
        return f

    def _text_width(self, w, text, tag):
        """量一段文字的像素宽度（取该标签的字体）。"""
        try:
            return self._guide_font(w, tag).measure(text)
        except Exception:
            return len(text) * 9

    def _guide_avail_width(self, w):
        """指南正文可用宽度（像素）。"""
        try:
            w.update_idletasks()
            px = w.winfo_width()
        except Exception:
            px = 0
        if px < 120:
            # 控件还没布局，按版面推算：画布窗口宽 - 滚动条 - 滚动条间距
            px = S(self.GUIDE_W - 6 - 5)
        # 减去左右内边距与基础左缩进
        return px - 2 * S(10) - S(2)

    def _guide_parts(self, text):
        """把一段文字拆成 [(片段, 是否高亮), ...]。"""
        parts = []
        for part in re.split(r'(「[^」]*」)', text):
            if not part:
                continue
            if part.startswith('「') and part.endswith('」'):
                parts.append((part[1:-1], True))
            else:
                parts.append((part, False))
        return parts

    @staticmethod
    def _slice_parts(chars, i, j):
        """把字符切片还原成 [(片段, 是否高亮), ...]。"""
        out = []
        buf = ''
        hl = chars[i][2]
        for k in range(i, j):
            ch, _, cur = chars[k]
            if cur != hl:
                if buf:
                    out.append((buf, hl))
                buf = ''
                hl = cur
            buf += ch
        if buf:
            out.append((buf, hl))
        return out

    def _wrap_paragraph(self, w, text, base_tag, limit):
        """把一段文字按像素宽度折成多行，返回 [[(片段, 是否高亮), ...], ...]。

        - 遵守中文禁则：行首不出现收尾标点，行尾不出现起始标点
        - 英文单词不从中间截断
        - 高亮片段是加粗字，按加粗宽度量，保证整行不会超出可用宽度
        """
        if limit <= 20:
            return [[(text, False)]]
        chars = []
        for seg, hl in self._guide_parts(text):
            font = self._guide_font(w, base_tag + '_hl' if hl else base_tag)
            for ch in seg:
                try:
                    width = font.measure(ch)
                except Exception:
                    width = 9
                chars.append((ch, width, hl))
        lines = []
        i = 0
        total = len(chars)
        while i < total:
            acc = 0
            j = i
            while j < total and acc + chars[j][1] <= limit:
                acc += chars[j][1]
                j += 1
            if j < total:
                cut = j
                moved = 0
                # 禁则一：下一行行首不能是收尾标点
                while (cut > i + 1 and chars[cut][0] in NO_LINE_START
                       and moved < 4):
                    cut -= 1
                    moved += 1
                # 禁则二：本行行尾不能是起始标点
                while cut > i + 1 and chars[cut - 1][0] in NO_LINE_END:
                    cut -= 1
                # 英文单词不从中间截断
                while (cut > i + 1 and is_word_char(chars[cut - 1][0])
                       and is_word_char(chars[cut][0])):
                    cut -= 1
                if cut <= i:
                    cut = i + 1
                j = cut
            lines.append(self._slice_parts(chars, i, j))
            i = j
        return lines

    def _guide_step(self, w, num, text):
        """一行步骤：编号 + 正文，正文折行后按悬挂缩进对齐。"""
        prefix = getattr(self, '_guide_hang', 0) - S(2)
        limit = getattr(self, '_guide_content_w', 400) - prefix
        lines = self._wrap_paragraph(w, text, 'step', limit)
        w.insert('end', '%02d' % num, 'num')
        w.insert('end', '   ', 'step')
        for i, line in enumerate(lines):
            if i:
                w.insert('end', '\n')
                self._insert_parts(w, line, 'step_cont')
            else:
                self._insert_parts(w, line, 'step')
        w.insert('end', '\n', 'step')

    def _insert_parts(self, w, parts, base_tag):
        """插入已折好的片段（普通标签 / 高亮标签）。"""
        for seg, hl in parts:
            if not seg:
                continue
            w.insert('end', seg, base_tag + '_hl' if hl else base_tag)

    def _insert_block(self, w, text, base_tag):
        """插入一段正文：按像素宽度折行，续行用 _cont 变体保持缩进一致。"""
        limit = getattr(self, '_guide_content_w', 400)
        lines = self._wrap_paragraph(w, text, base_tag, limit)
        for i, line in enumerate(lines):
            if i:
                w.insert('end', '\n')
                self._insert_parts(w, line, base_tag + '_cont')
            else:
                self._insert_parts(w, line, base_tag)

    def _initial_logs(self):
        self._append_log('DiPlay Toolbox v4.1 · 部署控制台已就绪', 'success')
        if apk_pack.find_pack_exe():
            self._append_log(
                '安装包：已加密内置，安装时本地解密，无需联网', 'muted')
        else:
            self._append_log(
                '安装包：不内置，安装时按车型平台从云端下载（R2 优先，OSS 兜底）',
                'muted')
        cloud = getattr(self, '_cloud_manifest', None)
        if cloud:
            source = ('远程签名清单'
                      if getattr(self, '_cloud_source', '') == 'remote'
                      else '内置清单')
            self._append_log(
                f'云端资源：{len(cloud["files"])} 个 APK（{source}），'
                '安装时从 R2 下载（失败自动切 OSS）',
                'muted')
        self._append_log('等待车机连接，连接后点击「刷新设备」', 'muted')

    def _poll_queue(self):
        try:
            while True:
                item = self._queue.get_nowait()
                kind = item[0]
                if kind == 'log':
                    self._append_log(item[1], item[2])
                elif kind == 'call':
                    try:
                        item[1](*item[2])
                    except Exception as e:
                        print('UI回调异常:', e)
        except queue.Empty:
            pass
        except Exception as e:
            print('队列处理异常:', e)
        try:
            self._poll_job = self.master.after(80, self._poll_queue)
        except Exception:
            pass

    def _post(self, fn, *args):
        self._queue.put(('call', fn, args))

    def log(self, message, level='info'):
        if threading.current_thread() is threading.main_thread():
            self._append_log(message, level)
        else:
            self._queue.put(('log', message, level))

    def _append_log(self, message, level='info'):
        colors = {
            'info': '#3B4C63', 'muted': '#7A8CA3', 'success': THEME['success'],
            'warn': THEME['warn'], 'error': THEME['danger'],
        }
        try:
            self.log_text.tag_configure('ts', foreground='#9AA9BC',
                                        font=F(8.2, family='Consolas'))
            self.log_text.tag_configure('msg_' + level,
                                        foreground=colors.get(level, colors['info']),
                                        font=F(9.3), spacing3=S(6))
            self.log_text.configure(state='normal')
            self.log_text.insert('end', datetime.now().strftime('%H:%M:%S') + '   ', 'ts')
            self.log_text.insert('end', message + '\n', 'msg_' + level)
            self.log_text.configure(state='disabled')
            self.log_text.see('end')
        except Exception as e:
            print('日志输出失败:', e)

    def clear_log(self):
        self.log_text.configure(state='normal')
        self.log_text.delete('1.0', 'end')
        self.log_text.configure(state='disabled')
        self._append_log('日志已清空', 'muted')

    # 需要授权才能使用的页签（DiPlay 应用商店不需要授权）
    LICENSED_TABS = {'cloud': '云端商店'}

    def switch_tab(self, name):
        # 2026-12-09：云端商店 / DiPlay 商店 未激活也允许打开查看页面信息，
        # 授权门禁下沉到「安装/下载」等实际操作（见 _require_license）。
        if name == self._tab:
            return
        self._tab = name
        pages = (
            ('guide', 'tab_guide', '_guide_window'),
            ('install', 'tab_install', '_install_window'),
            ('sign', 'tab_sign', '_sign_window'),
            ('terminal', 'tab_terminal', '_terminal_window'),
            ('log', 'tab_log', '_log_window'),
        )
        for key, btn_name, win_name in pages:
            btn = getattr(self, btn_name, None)
            if btn is not None:
                btn.set_style('tab_on' if key == name else 'tab_off')
            win = getattr(self, win_name, None)
            if win is not None:
                self.canvas.itemconfigure(
                    win, state='normal' if key == name else 'hidden')
        self.clear_btn.set_visible(name == 'log')
        if name == 'log':
            self.log_text.see('end')
        self._sync_launch_buttons()

    # ---------- 授权激活（操作级门禁：页面可看，安装/下载需授权）----------
    def _require_license(self, action='该功能'):
        """执行「使用类」操作前的授权门禁：页面可看，下载安装要授权。

        未激活：弹激活窗；已激活：后台再向云端名单复验一次（R2→OSS），
        复验通过后才继续原操作。这样名单里移除设备码会立刻生效。
        """
        if not self._licensed:
            self._pending_action = action
            # 传 'cloud'，弹窗里显示「云端商店」而不是「该功能」
            self._request_activation('cloud')
            return False
        self._verify_license_action(action)
        return False  # 复验通过后由 _on_license_action_checked 继续

    def _verify_license_action(self, action):
        """下载前后台复验云端授权名单，避免用内存里的旧状态放行。"""
        self.log('正在复验云端授权名单…', 'muted')

        def worker():
            try:
                ok, msg, _payload, source = check_license_cloud_ex(
                    load_license_code(), get_device_code(), online=True)
                self._post(self._on_license_action_checked,
                           ok, msg, source, action)
            except Exception as e:
                self._post(self._on_license_action_checked,
                           False, str(e), '', action)

        threading.Thread(target=worker, daemon=True).start()

    def _on_license_action_checked(self, ok, msg, source, action):
        self._licensed = bool(ok)
        self._license_source = source
        self._refresh_license_marks()
        if not ok:
            self.log('云端授权校验未通过：%s' % msg, 'warn')
            self._pending_action = action
            self._request_activation('cloud')
            return
        if source == 'cache':
            self.log('云端名单暂不可达，使用本地缓存授权（联网后自动复验）', 'warn')
        else:
            self.log('云端授权名单复验通过', 'success')
        retry = {
            'install_cloud_app': self.install_cloud_app,
            'install_cloud_store': self.install_cloud_store,
        }.get(action)
        if retry:
            retry(True)

    def _refresh_license_online(self):
        """授权名单刷新（已停用）。"""
        return

    def _apply_license_state(self, ok, msg, source):
        changed = bool(self._licensed) != bool(ok)
        self._licensed = bool(ok)
        self._license_source = source
        self._refresh_license_marks()
        if changed:
            if ok:
                self.log('云端授权名单复验通过', 'success')
            else:
                self.log('授权已失效：%s' % (msg or '云端名单已移除本机授权'), 'warn')

    def _request_activation(self, tab_name):
        """弹出功能激活窗；激活成功后自动重试被拦下的操作。"""
        if self._activation is not None:
            # 窗口可能被外部销毁（如 WM_DELETE_WINDOW 绕过 close），
            # 此时必须当作不存在，否则再点安装永远不弹。
            alive = False
            try:
                alive = bool(self._activation.winfo_exists())
            except Exception:
                alive = False
            if alive:
                try:
                    self._activation.lift()
                    self._activation.focus_force()
                except Exception:
                    pass
                return
            self._activation = None
        feature = self.LICENSED_TABS.get(tab_name, '该功能')
        self._pending_tab = tab_name
        try:
            self._activation = ActivationDialog(
                self.master, on_success=self._on_activated,
                on_close=lambda: setattr(self, '_activation', None),
                feature=feature)
        except Exception as e:
            self._activation = None
            self._pending_tab = None
            messagebox.showerror('错误', '授权窗口打开失败：%s' % e)

    def _on_activated(self, code=None):
        self._licensed = True
        self._license_source = 'cloud'  # 激活时已在线验过云端名单
        self._activation = None
        pending = self._pending_tab
        self._pending_tab = None
        action = getattr(self, '_pending_action', '')
        self._pending_action = ''
        self._append_log('授权激活成功，云端商店已解锁', 'success')
        self._refresh_license_marks()
        if pending and self._tab != pending:
            self.switch_tab(pending)
        # 自动重试刚才被授权拦下的操作（如「安装到车机」）
        if action:
            retry = {
                'install_store_app': self.install_store_app,
                'install_cloud_app': self.install_cloud_app,
                'install_cloud_store': self.install_cloud_store,
            }.get(action)
            if retry:
                # 激活弹窗已完成云端验签，直接执行，不再走一次门禁复验
                self.master.after(120, lambda fn=retry: fn(True))

    def _refresh_license_marks(self):
        """刷新云端商店的「需授权」标识。"""
        state = 'hidden' if self._licensed else 'normal'
        # 页签角标
        for item in getattr(self, '_license_badge_items', []):
            try:
                self.canvas.itemconfigure(item, state=state)
            except Exception:
                pass
        # 功能模块入口上的锁标
        for item in getattr(self, '_feature_lock_items', []):
            try:
                self.canvas.itemconfigure(item, state=state)
            except Exception:
                pass
        # 页面内授权状态条（云端商店常驻显示，不随授权隐藏）
        self._update_cloud_license_bar()

    def _sync_license_ui(self):
        """按当前授权状态同步所有标识（启动阶段只读缓存，不阻塞界面）。"""
        self._licensed = has_valid_license()
        self._license_source = 'cache' if self._licensed else ''
        self._refresh_license_marks()

    # ---------- 状态展示 ----------
    def _set_status(self, text, color):
        try:
            self.canvas.itemconfigure(self._status_text, text=text, fill=color)
            self.canvas.itemconfigure(self._status_dot, fill=color)
            photo = self._dot_photos.get(color)
            if photo is not None:
                self.canvas.itemconfigure(self._status_glow_item, image=photo)
        except Exception:
            pass

    def _refresh_header_status(self):
        if self._flash_active:
            return
        if self._busy:
            self._set_status('正在执行任务…', THEME['warn'])
        elif self.devices:
            self._set_status(f'已连接 {len(self.devices)} 台设备', THEME['success'])
        else:
            self._set_status('未检测到设备', THEME['dim'])

    def _flash(self, text):
        self._flash_active = True
        self._set_status(text, THEME['warn'])
        if self._flash_job:
            try:
                self.master.after_cancel(self._flash_job)
            except Exception:
                pass

        def restore():
            self._flash_active = False
            self._flash_job = None
            self._refresh_header_status()

        self._flash_job = self.master.after(2600, restore)

    def _set_device_line(self, text, color):
        try:
            self.canvas.itemconfigure(self._device_line, text=text, fill=color)
            self.canvas.itemconfigure(self._device_dot, fill=color)
        except Exception:
            pass

    def _set_console_status(self, text, color):
        try:
            self.canvas.itemconfigure(self._console_state, text=text, fill=color)
            self.canvas.itemconfigure(self._console_dot, fill=color)
        except Exception:
            pass

    def _set_busy(self, busy):
        if self._busy == busy:
            return
        self._busy = busy
        for btn in (self.storage_btn, self.refresh_btn, self.seg_system):
            btn.set_enabled(not busy)
        self._update_module_state()
        self._set_console_status('执行中…' if busy else '就绪',
                                 THEME['warn'] if busy else THEME['success'])
        self._refresh_header_status()

    # ---------- 系统 / 设备 ----------
    SYSTEM_CHOICES = ('梧桐', '飞鱼', '一代CS75P', 'UNI-T基础款', 'CS55PLUS蓝鲸版')

    def _system_label(self):
        name = (self.system_var.get() or '').strip()
        return (name or '选择车型平台') + '   ▾'

    def _pick_system(self):
        """车型平台选择：自绘弹层，不用系统菜单。"""
        if self._busy:
            return
        if getattr(self, '_platform_popup', None) is not None:
            return
        self._platform_popup = PlatformPopup(self)

    def set_system(self, name):
        self.system_var.set(name)
        if hasattr(self, 'seg_system'):
            self.seg_system.set_text(self._system_label())
            self.seg_system.set_style('seg_on')
        self._update_module_state()

    def set_diplay_version(self, name):
        """旧版投屏版本入口，已随界面改版移除。"""
        return

    def _apply_version_styles(self):
        """旧版投屏版本样式，已随界面改版移除。"""
        return

    def _update_module_state(self):
        rows = getattr(self, '_feature_rows', None)
        if not rows:
            return
        for row in rows:
            tile = row.get('tile')
            if tile is not None:
                tile.set_enabled(not self._busy)

    def _apk_available(self, apk_name):
        if find_local_apk(self.base_dir, apk_name):
            return True
        cloud = getattr(self, '_cloud_manifest', None)
        if cloud and apk_name in cloud.get('files', {}):
            return True
        return apk_name in getattr(self, '_packed_names', set())

    def _platform_prefix(self):
        """当前平台的文件名前缀。"""
        return {'梧桐': 'wt', '飞鱼': 'fy', '一代CS75P': 'cs75p',
                'UNI-T基础款': 'unit', 'CS55PLUS蓝鲸版': '55p'}.get(
                    self.system_var.get(), '')

    def _diplay_apk(self):
        """投屏包：按平台自动选默认发行版（fxb）。"""
        prefix = self._platform_prefix() or 'wt'
        return f'{prefix}-DiPlay-fxb.apk'

    def _diplay_package(self):
        return 'com.shihab.diplay'

    def _proj_label(self):
        return 'DiPlay'

    def _module_apk(self, module):
        prefix = self._platform_prefix()
        if not prefix:
            return ''
        return f'{prefix}-{module}.apk'

    def _check_system(self):
        if not self.system_var.get():
            self.switch_tab('log')
            self.log('请先在右侧选择车机系统（梧桐 / 飞鱼 / 一代CS75P / '
                     'UNI-T基础款 / CS55PLUS蓝鲸版）', 'warn')
            self._flash('请先选择系统平台')
            return False
        return True

    def _check_ready(self):
        if self._busy:
            self._flash('当前任务正在执行，请稍候')
            return False
        if not self._check_system():
            return False
        if not self._device_id:
            self.switch_tab('log')
            self.log('未检测到设备，请连接车机并点击「刷新设备」', 'warn')
            self._flash('请先连接车机设备')
            return False
        return True

    def refresh_devices(self, silent=False):
        if self._devices_loading:
            return
        self._devices_loading = True
        self._set_device_line('正在扫描设备…', THEME['warn'])
        if not silent:
            self.log('正在扫描已连接的设备…', 'info')

        def task():
            devices = []
            try:
                adb_path = os.path.join(self.base_dir, 'adb.exe')
                if not os.path.exists(adb_path):
                    raise FileNotFoundError('adb.exe')
                result = subprocess.run(
                    [adb_path, 'devices'], capture_output=True, text=True,
                    timeout=15, creationflags=CREATE_NO_WINDOW)
                for line in result.stdout.splitlines()[1:]:
                    parts = line.split('\t')
                    if len(parts) >= 2 and parts[0].strip():
                        devices.append(parts[0].strip())
            except FileNotFoundError:
                self.log('未找到 adb.exe，请确认工具文件完整', 'error')
            except subprocess.TimeoutExpired:
                self.log('ADB 扫描超时，请检查连接', 'error')
            except Exception as e:
                self.log(f'设备扫描异常：{e}', 'error')
            finally:
                self._devices_loading = False
                self._post(self.update_device_list, devices)

        threading.Thread(target=task, daemon=True).start()

    def update_device_list(self, devices=None):
        if devices is not None:
            self.devices = devices
        if self.devices:
            if self.current_device.get() not in self.devices:
                self.current_device.set(self.devices[0])
            self._device_id = self.current_device.get()
            self.select_field.set_value(self._device_id)
            self._set_device_line('已连接 · ' + self._device_id, THEME['success'])
            self.log(f'设备列表已更新，共 {len(self.devices)} 台', 'success')
        else:
            self.current_device.set('')
            self._device_id = ''
            self.select_field.set_value('未检测到设备', muted=True)
            self._set_device_line('等待车机连接…', THEME['dim'])
            self.log('未检测到连接设备，请检查 USB 连接与 ADB 调试', 'warn')
        self._refresh_header_status()

    def open_device_popup(self):
        if self._popup is not None:
            return
        if self._busy:
            self._flash('当前任务正在执行，请稍候')
            return
        self._popup = DevicePopup(self)

    def select_device(self, device_id):
        self.current_device.set(device_id)
        self._device_id = device_id
        self.select_field.set_value(device_id)
        self._set_device_line('已连接 · ' + device_id, THEME['success'])
        self._refresh_header_status()

    # ---------- ADB ----------
    def _adb_base(self):
        adb = os.path.join(self.base_dir, 'adb.exe')
        return [adb, '-s', self._device_id] if self._device_id else [adb]

    def _run_adb(self, args, input_text=None, timeout=30):
        return subprocess.run(
            self._adb_base() + args, input=input_text, capture_output=True,
            text=True, timeout=timeout, creationflags=CREATE_NO_WINDOW)

    def adb_command(self, command, need_shell=False, hide_output=False):
        try:
            args = ['shell', command] if need_shell else command.split()
            result = self._run_adb(args, input_text='adb36987\n' if need_shell else None)

            if hide_output:
                return result.returncode == 0

            if 'push' in command.lower():
                if result.returncode == 0:
                    file_name = os.path.basename(command.split()[0])
                    self.log(f"{file_name} 推送成功", 'success')
                else:
                    error = self.parse_push_error(result.stderr or result.stdout)
                    self.log(f"推送失败：{error}", 'error')
            else:
                out = (result.stdout or '').strip()
                err = (result.stderr or '').strip()
                if out:
                    self.log(out, 'info')
                if err:
                    self.log(err, 'error' if result.returncode != 0 else 'muted')

            return result.returncode == 0

        except subprocess.TimeoutExpired:
            self.log("命令执行超时，请检查连接", 'error')
            return False
        except FileNotFoundError:
            self.log("未找到 adb.exe，请确认工具文件完整", 'error')
            return False
        except Exception as e:
            self.log(f"异常错误：{str(e)}", 'error')
            return False

    def adb_push(self, local, remote):
        try:
            result = self._run_adb(['push', local, remote], timeout=180)
        except subprocess.TimeoutExpired:
            self.log('安装包推送超时，请检查连接', 'error')
            return False
        except Exception as e:
            self.log(f'推送异常：{e}', 'error')
            return False
        output = ((result.stdout or '') + (result.stderr or '')).strip()
        if result.returncode == 0 and 'error' not in output.lower():
            # 日志必须显示真正推到车机上的文件名（remote），
            # 不能显示临时明文文件名 pkg_<uuid>.apk，否则看起来像文件名被改了。
            self.log(f"{os.path.basename(remote)} 推送成功", 'success')
            return True
        self.log('推送失败：' + self.parse_push_error(output), 'error')
        return False

    def parse_push_error(self, error):
        error_map = {
            'No space': '设备存储空间不足',
            'Permission denied': '权限被拒绝',
            'No such file': '本地文件不存在或远端路径异常',
            'Read-only file system': '文件系统只读',
            'connect failed': '设备连接失败',
            'device not found': '未找到设备',
        }
        return next((v for k, v in error_map.items() if k in error),
                    f"未知错误：{error[:80]}" if error else '未知错误')

    def _run_task(self, title, fn):
        if self._busy:
            self._flash('当前任务正在执行，请稍候')
            return
        self.switch_tab('log')
        self._set_busy(True)

        def worker():
            try:
                fn()
            except Exception as e:
                self.log(f"{title}异常：{e}", 'error')
            finally:
                self._post(self._set_busy, False)

        threading.Thread(target=worker, daemon=True).start()

    # ---------- 功能动作 ----------
    def install_driver(self):
        if not self._check_ready():
            return
        self._install_apk(self._diplay_apk(), self._proj_label(),
                          self.system_var.get())

    def install_driver2(self):
        if not self._check_ready():
            return
        self._install_module('xbq', '悬浮球')

    def install_driver3(self):
        if not self._check_ready():
            return
        self._install_module('carlink', 'Carlink')

    def install_store(self):
        if not self._check_ready():
            return
        self._install_module('DiPlayStore', 'DiPlay 商店')

    def install_openc(self):
        if not self._check_ready():
            return
        self._install_module('OpenHC', 'OpenHC 互联')

    def _install_module(self, module, display):
        apk_name = self._module_apk(module)
        if not apk_name:
            self.switch_tab('log')
            self.log(f'{display} 暂不支持该系统平台', 'warn')
            return
        self._install_apk(apk_name, display, self.system_var.get())

    def _install_apk(self, apk_name, display, system_name):
        self._run_task(display + ' 安装',
                       lambda: self._install_task(apk_name, display, system_name))

    def _cloud_package_of(self, apk_name):
        """从云端清单原始数据里取某个 APK 对应的包名（清单条目带 package）。"""
        payload = getattr(self, '_cloud_payload', None) or {}
        entry = (payload.get('files') or {}).get(apk_name)
        if isinstance(entry, dict):
            return entry.get('package') or ''
        return ''

    def _install_task(self, apk_name, display, system_name):
        import shutil
        import tempfile

        apk_path = find_local_apk(self.base_dir, apk_name)
        packed_exe = None
        packed_index = None
        cloud_manifest = None

        if not apk_path:
            candidate = apk_pack.find_pack_exe()
            if candidate:
                try:
                    candidate_index = apk_pack.read_index(candidate)
                    if apk_name in candidate_index['files']:
                        packed_exe = candidate
                        packed_index = candidate_index
                except Exception:
                    packed_exe = None

        if not apk_path and not packed_exe:
            cloud_manifest = getattr(self, '_cloud_manifest', None)
            if not cloud_manifest:
                try:
                    cloud_manifest = cloud_apk.load_manifest(self.base_dir)
                except Exception:
                    cloud_manifest = None
            if not cloud_manifest:
                # 发布版不内置 APK，这里现场拉一次签名清单再下载。
                self.log('正在获取云端清单…', 'muted')
                try:
                    payload = cloud_remote.fetch_remote_manifest(timeout=20)
                    cloud_manifest = cloud_apk.normalize_manifest(payload)
                    cloud_manifest = cloud_apk.use_r2_source(cloud_manifest)
                except Exception:
                    self.log('错误：无法获取云端应用清单，请检查网络后重试', 'error')
                    self.log('提示：安装包改为联网下载，需要能正常访问外网。', 'muted')
                    return
                self._cloud_manifest = cloud_manifest
                self._cloud_source = 'remote'
                # 原始清单里带 package 字段，记住它才能在安装后启动应用
                self._cloud_payload = payload
            if apk_name not in cloud_manifest['files']:
                self.log(f'错误：云端没有 {apk_name}，请确认车型平台是否选对', 'error')
                return

        self.log(f"开始安装 {display}（{system_name}系统）…", 'info')
        self.log(f"安装包：{apk_name}", 'muted')
        temp_dir = tempfile.mkdtemp(prefix='diplay_')
        # 用原始 APK 名（带 .apk）作为临时文件名：随机长名 pkg_<32位>.apk
        # 在车机/adb push 输出里显示不全，容易被误认为文件名被改。
        # temp_dir 本身是随机的，明文文件仍只在临时目录中短暂存在。
        temp_apk = os.path.join(temp_dir, apk_name)
        try:
            if packed_exe:
                self.log('正在解出内置安装包…', 'muted')
                apk_pack.extract_apk(packed_exe, apk_name, temp_apk, packed_index)
            elif cloud_manifest:
                entry = cloud_manifest['files'][apk_name]
                total_mb = entry['size'] / 1024 / 1024
                self.log(f'正在从云端下载安装包（{total_mb:.1f} MB）…', 'info')
                last_pct = [-10]

                def on_progress(done, total):
                    pct = 100 if total <= 0 else int(done * 100 / total)
                    if pct >= last_pct[0] + 10 or done >= total:
                        last_pct[0] = pct - (pct % 10)
                        self.log(f'云端下载进度：{pct}%', 'muted')

                cloud_apk.download_apk(
                    cloud_manifest, apk_name, temp_apk, progress=on_progress,
                    license_key=load_license_code())
            else:
                shutil.copy2(apk_path, temp_apk)
        except Exception as e:
            self.log(f"错误：安装包准备失败（{e}）", 'error')
            shutil.rmtree(temp_dir, ignore_errors=True)
            return

        remote = f"/storage/emulated/0/{apk_name}"
        try:
            self.log('推送安装包中…', 'info')
            if not self.adb_push(temp_apk, remote):
                self.log('推送失败，安装中止', 'error')
                return

            # 推送完成后立即删除本地明文安装包，减少暴露时间。
            try:
                os.remove(temp_apk)
            except OSError:
                pass

            self.log('安装应用中，请稍候…', 'info')
            self._pm_install(remote, display, self._cloud_package_of(apk_name))

            self.adb_command(f"rm {remote}", need_shell=True, hide_output=True)
        finally:
            try:
                os.remove(temp_apk)
            except OSError:
                pass
            shutil.rmtree(temp_dir, ignore_errors=True)
            self.log('安装流程结束', 'muted')

    def _pm_install(self, remote, display, pkg=''):
        """直接覆盖安装，失败时不卸载、不重装。

        安装成功后记住包名，各页面的「启动应用」按钮就能直接拉起它。
        传了 pkg 就直接用；没传就用安装前后的包名差集推断。
        """
        cmd = ['shell', 'pm', 'install', '-r', '-d', '-t', remote]
        before = None
        if not pkg:
            before = self._device_packages()
        try:
            result = self._run_adb(cmd, input_text='adb36987\n', timeout=180)
        except subprocess.TimeoutExpired:
            self.log('安装超时，请检查车机状态', 'error')
            return False

        output = ((result.stdout or '') + (result.stderr or '')).strip()
        if result.returncode == 0 and 'Success' in output:
            if not pkg and before is not None:
                pkg = self._new_package_since(before)
            self._set_launch_target(pkg, display)
            if pkg:
                self.log(f"{display} 安装完成，可点击「启动应用」继续", 'success')
            else:
                self.log(f"{display} 安装完成", 'success')
            return True

        self.log(f"安装失败：{output[:200] or '未知错误'}", 'error')
        return False

    def start_app(self):
        if not self._check_ready():
            return
        pkg = self._diplay_package()
        label = self._proj_label()
        self._start_task(label, [
            f"am start -n {pkg}/com.shilapi.xcertplay.DiPlayActivity",
            f"monkey -p {pkg} -c android.intent.category.LAUNCHER 1",
        ], f'{label} 已启动，请查看车机屏幕')

    def start_app2(self):
        if not self._check_ready():
            return
        self._start_task('悬浮球', [
            "monkey -p com.shere.assistivetouch -c android.intent.category.LAUNCHER 1",
        ], '小白球已启动，请在车机设置中开启无障碍与悬浮权限')

    def start_app3(self):
        if not self._check_ready():
            return
        self._start_task('Carlink', [
            "am start -n com.wt.phonelink/com.ucarhu.demo.UCarDemoActivity",
            "monkey -p com.wt.phonelink -c android.intent.category.LAUNCHER 1",
        ], 'Carlink 已启动，请查看车机屏幕')

    def start_store(self):
        if not self._check_ready():
            return
        self._start_task('DiPlay 商店', [
            "am start -n com.diplay.store/com.diplay.store.MainActivity",
            "monkey -p com.diplay.store -c android.intent.category.LAUNCHER 1",
        ], 'DiPlay 商店已启动，请查看车机屏幕')

    def start_openc(self):
        if not self._check_ready():
            return
        self._start_task('OpenHC 互联', [
            "am start -n io.github.gcbond.openhc/io.github.gcbond.openhc.MainActivity",
            "monkey -p io.github.gcbond.openhc -c android.intent.category.LAUNCHER 1",
        ], 'OpenHC 已启动，请在手机上连接 HiCar')

    def _start_task(self, display, commands, ok_msg):
        def task():
            self.log(f"正在启动 {display}，请查看车机屏幕…", 'info')
            for cmd in commands:
                if self.adb_command(cmd, need_shell=True, hide_output=True):
                    self.log(ok_msg, 'success')
                    return
            self.log(f"{display} 启动失败，请检查设备连接或安装状态", 'error')

        self._run_task('启动 ' + display, task)

    def check_space(self):
        if self._busy:
            self._flash('当前任务正在执行，请稍候')
            return
        if not self._device_id:
            self.switch_tab('log')
            self.log('未检测到设备，请连接车机并点击「刷新设备」', 'warn')
            self._flash('请先连接车机设备')
            return

        def task():
            self.log('正在读取车机存储空间…', 'info')
            self.adb_command('df -h', need_shell=True)

        self._run_task('查看空间', task)

    # ==================== 直装（与手机版工具箱同款逻辑） ====================
    def pick_local_apk(self):
        """选择本地 APK；解析出包名与版本后交给安装/启动。"""
        try:
            path = filedialog.askopenfilename(
                title='选择要安装的 APK', filetypes=[('APK 安装包', '*.apk')])
        except Exception as e:
            self.log(f'打开文件对话框失败：{e}', 'error')
            return
        if not path:
            return
        pkg, ver, vc = parse_apk_manifest(path)
        self._local_apk = path
        self._local_pkg = pkg
        self._local_ver = ver
        self._sync_launch_buttons()
        name = os.path.basename(path)
        try:
            size_mb = os.path.getsize(path) / 1024 / 1024
        except OSError:
            size_mb = 0
        self.install_file_label.configure(text=f'{name} · {size_mb:.1f} MB')
        detail = f'包名 {pkg or "未知"}'
        if ver:
            detail += f'    版本 {ver}' + (f' (vc{vc})' if vc else '')
        self.install_info_label.configure(text=detail)
        self.log(f'已选择安装包：{name}', 'info')

    def _require_device(self, action):
        if self._busy:
            self._flash('当前任务正在执行，请稍候')
            return False
        if not self._device_id:
            self.log(f'{action}前请先连接车机设备', 'warn')
            self._flash('请先连接车机设备')
            return False
        return True

    def install_local_apk(self):
        if not self._local_apk:
            self._flash('请先浏览选择一个 APK')
            return
        if not self._require_device('直装'):
            return
        path = self._local_apk
        name = os.path.basename(path)
        display = self._local_pkg or name

        def task():
            self.log(f'开始直装 {name}…', 'info')
            temp_dir = tempfile.mkdtemp(prefix='diplay_')
            temp_apk = os.path.join(temp_dir, name)
            remote = f'/storage/emulated/0/{name}'
            try:
                shutil.copy2(path, temp_apk)
                if not self.adb_push(temp_apk, remote):
                    self.log('推送失败，安装中止', 'error')
                    return
                try:
                    os.remove(temp_apk)
                except OSError:
                    pass
                self._pm_install(remote, display, self._local_pkg)
                self.adb_command(f'rm {remote}', need_shell=True, hide_output=True)
            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)

        self._run_bg('直装安装', task)

    def launch_local_apk(self):
        """兼容旧接口：启动当前选中的本地 APK。"""
        self.launch_last_app()

    # ---------- 启动刚装好的应用 ----------
    def _launch_target(self):
        """当前「启动应用」该启动谁：直装页优先用选中的本地包。"""
        if self._tab == 'install' and getattr(self, '_local_pkg', ''):
            return self._local_pkg
        return getattr(self, '_last_launch_pkg', '')

    def _mk_launch_btn(self, parent, text='启动应用'):
        """各页面的「启动应用」按钮：没有可启动目标时置灰。"""
        btn = self._mk_btn(parent, text, self.launch_last_app)
        btn.configure(state='disabled', disabledforeground='#A9B7C9')
        btns = getattr(self, '_launch_btns', None)
        if btns is None:
            btns = self._launch_btns = []
        btns.append(btn)
        return btn

    def _set_launch_target(self, pkg, name=''):
        """记录刚装好的应用，让「启动应用」按钮可用（可能在后台线程里调用）。"""
        self._last_launch_pkg = pkg or ''
        self._last_launch_name = name or pkg or ''
        if threading.current_thread() is threading.main_thread():
            self._sync_launch_buttons()
        else:
            self._post(self._sync_launch_buttons)

    def _sync_launch_buttons(self):
        state = 'normal' if self._launch_target() else 'disabled'
        for btn in getattr(self, '_launch_btns', []):
            try:
                btn.configure(state=state)
            except Exception:
                pass

    def launch_last_app(self):
        """启动刚安装上去的应用（没有目标时提示先安装）。"""
        pkg = self._launch_target()
        if not pkg:
            self._flash('还没有可启动的应用，请先安装一个')
            return
        if not self._require_device('启动应用'):
            return
        name = getattr(self, '_last_launch_name', '') or pkg

        def task():
            self.log(f'正在启动 {name}（{pkg}）…', 'info')
            ok = self.adb_command(
                f'monkey -p {pkg} -c android.intent.category.LAUNCHER 1',
                need_shell=True, hide_output=True)
            if ok:
                self.log(f'{name} 已启动，请查看车机屏幕', 'success')
            else:
                self.log('启动失败，请确认应用已经安装', 'error')

        self._run_bg('启动应用', task)

    def _device_packages(self):
        """车机当前的包名集合（用来判断刚装上去的是哪个应用）。"""
        try:
            result = self._run_adb(['shell', 'pm', 'list', 'packages'],
                                   input_text='adb36987\n', timeout=45)
        except Exception:
            return set()
        out = result.stdout or ''
        return {line.strip().split(':')[-1] for line in out.splitlines()
                if line.strip().startswith('package:')}

    def _new_package_since(self, before):
        """安装后新冒出来的包名（只装了一个时用它）。"""
        after = self._device_packages()
        new = [p for p in after - before if p]
        return new[0] if len(new) == 1 else ''

    def connect_wifi_adb(self):
        ip = (self._wifi_ip_var.get() or '').strip()
        port = (self._wifi_port_var.get() or '').strip() or '5555'
        if not ip:
            self._flash('请先填写车机 IP')
            return
        if ':' in ip:
            # 允许直接粘 IP:端口
            ip, _, port = ip.partition(':')
        target = f'{ip}:{port}'
        adb = os.path.join(self.base_dir, 'adb.exe')

        def task():
            self.log(f'正在连接无线 ADB {target}…', 'info')
            try:
                result = subprocess.run(
                    [adb, 'connect', target], capture_output=True, text=True,
                    timeout=30, creationflags=CREATE_NO_WINDOW)
            except Exception as e:
                self.log(f'无线连接失败：{e}', 'error')
                return
            out = ((result.stdout or '') + (result.stderr or '')).strip()
            if 'connected to' in out and 'cannot' not in out.lower():
                self.log(f'无线设备已连接：{target}', 'success')
                self._post(self.refresh_devices)
            else:
                self.log('无线连接失败：' + (out[:140] or '未知错误'), 'error')

        self._run_bg('无线连接', task)

    # ==================== 无线 ADB（多路径 + CNXN 握手验证） ====================
    # 与手机版 AdbManager.enableWifiAdb 同方案：不以命令回执判成功，而是对候选 IP
    # 发起真正的 ADB CNXN 握手，收到 device: Banner 才算端口确实在监听 adbd。
    _WIFI_ADB_CNXN = 0x4E584E43
    _WIFI_ADB_MAGIC = 0x487454FF
    _WIFI_ADB_VERSION = 0x01000000
    _WIFI_ADB_MAXDATA = 4096

    @staticmethod
    def _wifi_le32(v):
        return bytes((v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF, (v >> 24) & 0xFF))

    @classmethod
    def _wifi_cnxn_header(cls, banner_len, banner):
        head = b''.join([
            cls._wifi_le32(cls._WIFI_ADB_CNXN),
            cls._wifi_le32(cls._WIFI_ADB_VERSION),
            cls._wifi_le32(cls._WIFI_ADB_MAXDATA),
            cls._wifi_le32(cls._WIFI_ADB_MAGIC),
            cls._wifi_le32(banner_len),
        ])
        chk = sum(int.from_bytes(head[i:i + 4], 'little') for i in range(0, 16, 4)) & 0xFFFFFFFF
        return head + cls._wifi_le32(chk)

    @classmethod
    def _wifi_probe_cnxn(cls, ip, port, timeout_ms=900):
        """发 ADB CNXN 包，确认对端是真正的 adbd（回 device:* Banner）。"""
        s = None
        try:
            s = socket.socket()
            s.settimeout(timeout_ms / 1000.0)
            s.connect((ip, port))
            banner = b'host::features=shell_v2,cmd\0'
            s.sendall(cls._wifi_cnxn_header(len(banner), banner) + banner)
            hdr = b''
            while len(hdr) < 24:
                chunk = s.recv(24 - len(hdr))
                if not chunk:
                    return False
                hdr += chunk
            cmd = int.from_bytes(hdr[0:4], 'little')
            magic = int.from_bytes(hdr[8:12], 'little')
            dlen = int.from_bytes(hdr[12:16], 'little')
            if cmd != cls._WIFI_ADB_CNXN or magic != cls._WIFI_ADB_MAGIC:
                return False
            if dlen < 0 or dlen > cls._WIFI_ADB_MAXDATA:
                return False
            data = b''
            while len(data) < dlen:
                chunk = s.recv(dlen - len(data))
                if not chunk:
                    return False
                data += chunk
            return data.startswith(b'device:')
        except Exception:
            return False
        finally:
            if s is not None:
                try:
                    s.close()
                except Exception:
                    pass

    @staticmethod
    def _wifi_valid_ip(ip):
        parts = ip.split('.')
        if len(parts) != 4:
            return False
        for p in parts:
            try:
                v = int(p)
            except ValueError:
                return False
            if v < 0 or v > 255:
                return False
        if ip.startswith(('127.', '0.', '169.254.')) or ip.endswith(('.0', '.255')):
            return False
        return True

    def _wifi_run(self, args, input_text=None, timeout=20):
        """执行 adb.exe（不带 -s，避免 adbd 重启后 USB 序列号失效）。"""
        adb = os.path.join(self.base_dir, 'adb.exe')
        try:
            return subprocess.run(
                [adb] + args, input=input_text, capture_output=True,
                text=True, timeout=timeout, creationflags=CREATE_NO_WINDOW)
        except Exception as e:
            class _R:
                stdout = ''
                stderr = str(e)
            return _R()

    def _wifi_sh(self, cmd, timeout=10):
        """执行车机 shell 命令，自动输入内置 shell 密码。"""
        r = self._wifi_run(['shell', cmd], input_text='adb36987\n', timeout=timeout)
        out = ((r.stdout or '') + (r.stderr or '')).strip()
        return out

    @staticmethod
    def _wifi_denied(s):
        if not s:
            return True
        low = s.lower()
        return any(k in low for k in (
            'permission denied', 'denied', 'not found', 'no such',
            'failed', 'permission denial', 'read-only', 'operation not permitted'))

    @staticmethod
    def _wifi_oneline(s, limit=160):
        t = ' '.join((s or '').split())
        return t[:limit] + '...' if len(t) > limit else t

    def _wifi_collect_ips(self, trace):
        """全网卡 IP 探测：默认路由 src 优先，再 wlan0/eth0、全网卡 ip addr / ifconfig。"""
        ordered, all_ips = [], []
        pat = re.compile(r'\b(\d{1,3}(?:\.\d{1,3}){3})\b')
        src = re.compile(r'src\s+(\d{1,3}(?:\.\d{1,3}){3})')

        def add(text, pattern, priority=False):
            for m in pattern.finditer(text or ''):
                ip = m.group(1)
                if not self._wifi_valid_ip(ip):
                    continue
                bucket = ordered if priority else all_ips
                if ip not in bucket and ip not in ordered:
                    bucket.append(ip)

        route = self._wifi_sh('ip route get 1.1.1.1', 6)
        if self._wifi_denied(route):
            route = self._wifi_sh('ip route', 6)
        add(route, src, True)
        for cmd in ('getprop dhcp.wlan0.ipaddress', 'getprop dhcp.eth0.ipaddress',
                    'ip -f inet addr show wlan0', 'ip -f inet addr show', 'ifconfig', 'ip route'):
            add(self._wifi_sh(cmd, 6), pat, cmd.endswith('wlan0') or 'dhcp' in cmd)
        for ip in all_ips:
            if ip not in ordered:
                ordered.append(ip)
        trace.append('候选 IP: %s' % ordered)
        return ordered

    def _wifi_find_host(self, ips, port, trace):
        for ip in ips:
            if self._wifi_probe_cnxn(ip, port):
                trace.append('验证成功: %s:%d 响应 ADB CNXN' % (ip, port))
                return ip
        trace.append('端口 %d 未检测到 adbd 监听' % port)
        return None

    def _wifi_wait_usb(self, seconds, trace):
        """adbd 重启后通过 adb devices 确认 USB 会话恢复。"""
        for _ in range(seconds):
            time.sleep(1)
            out = ((self._wifi_run(['devices'], timeout=8).stdout or ''))
            if any('device' in ln and 'offline' not in ln and 'unauthorized' not in ln
                   for ln in out.splitlines()[1:] if ln.strip()):
                trace.append('USB ADB 会话已恢复')
                return True
        trace.append('USB ADB 会话未能在 %d 秒内恢复' % seconds)
        return False

    def _wifi_restart_adbd(self, trace):
        """单条 ctl.restart 重启，避免 stop adbd 杀死执行它的 shell。"""
        trace.append('重启 adbd (setprop ctl.restart adbd)')
        out = self._wifi_sh('setprop ctl.restart adbd', 3)
        if self._wifi_denied(out):
            self._wifi_run(['shell', '(stop adbd; start adbd) >/dev/null 2>&1 &'],
                           input_text='adb36987\n', timeout=4)
            trace.append('ctl.restart 不可用，改用后台 stop/start 兜底')

    def _wifi_try_tcpip(self, port, ips, trace):
        trace.append('尝试 adb tcpip 服务，端口 %d' % port)
        r = self._wifi_run(['tcpip', str(port)], timeout=15)
        out = ((r.stdout or '') + (r.stderr or '')).strip()
        trace.append('tcpip 服务返回: %s' % self._wifi_oneline(out))
        if 'error' in out.lower() or 'cannot' in out.lower():
            self._wifi_wait_usb(3, trace)
            return None
        time.sleep(1.6)
        ip = self._wifi_find_host(ips, port, trace)
        if ip:
            return ip
        self._wifi_wait_usb(8, trace)
        return None

    def _wifi_try_setprop(self, port, ips, trace):
        cmd = 'setprop service.adb.tcp.port %d' % port
        out = self._wifi_sh(cmd, 10)
        trace.append('%s => %s' % (cmd, self._wifi_oneline(out)))
        if self._wifi_denied(out):
            trace.append('shell 域无权限设置该属性，跳过')
            return None
        self._wifi_restart_adbd(trace)
        time.sleep(1.8)
        ip = self._wifi_find_host(ips, port, trace)
        if ip:
            return ip
        self._wifi_wait_usb(8, trace)
        return None

    def _wifi_enable_devopts(self, trace):
        trace.append('尝试打开开发者选项中的 USB 调试 / 无线调试开关')
        self._wifi_sh('settings put global adb_enabled 1', 6)
        self._wifi_sh('settings put secure adb_wireless_enabled 1', 6)
        self._wifi_sh('settings put secure adb_wireless_no_prompt 1', 6)
        check = self._wifi_sh('settings get secure adb_wireless_enabled', 6)
        trace.append('adb_wireless_enabled=%s' % self._wifi_oneline(check))
        return check.lower() != 'null' and not self._wifi_denied(check)

    def enable_wifi_adb_via_usb(self):
        """USB 已连上车机时多路径开启无线 ADB，CNXN 握手验证后自动连接。"""
        if not self._require_device('下发无线调试'):
            return

        def task():
            trace = ['=== 开启无线 ADB 开始，目标端口 5555 ===']
            self._post(self.log, '正在开启无线 ADB…', 'info')

            # 0. 能力探测
            id_out = self._wifi_sh('id', 5)
            root = 'uid=0' in id_out
            trace.append('shell 身份: %s' % self._wifi_oneline(id_out))
            trace.append('SDK: %s  ro.debuggable=%s  service.adb.tcp.port=%s  persist.adb.tcp.port=%s' % (
                self._wifi_oneline(self._wifi_sh('getprop ro.build.version.sdk', 5)),
                self._wifi_oneline(self._wifi_sh('getprop ro.debuggable', 5)),
                self._wifi_oneline(self._wifi_sh('getprop service.adb.tcp.port', 5)),
                self._wifi_oneline(self._wifi_sh('getprop persist.adb.tcp.port', 5))))

            # 1. adb root 服务（不依赖 su）
            if not root:
                r = self._wifi_run(['root'], timeout=15)
                out = ((r.stdout or '') + (r.stderr or '')).strip()
                trace.append('adb root 服务: %s' % self._wifi_oneline(out))
                if 'restarting' in out.lower() or not out:
                    self._wifi_wait_usb(8, trace)
                    id_out = self._wifi_sh('id', 5)
                    root = 'uid=0' in id_out
                    trace.append('adb root 后身份: %s' % self._wifi_oneline(id_out))

            # 2. su 兜底
            su = False
            if not root:
                sid = self._wifi_sh('su -c id 2>&1', 8)
                su = 'uid=0' in sid
                trace.append('su 可用性: %s' % su)

            # 3. 全网卡 IP 采集
            ips = self._wifi_collect_ips(trace)
            if not ips:
                self._post(self.log, '车机未获取到局域网 IP，请先让车机连 WiFi 或手机热点\n' + '\n'.join(trace), 'error')
                return

            port = 5555
            hit_ip, hit_port, method = None, port, ''
            for p in (5555, 5556, 5554, 5577):
                ip = self._wifi_try_tcpip(p, ips, trace)
                if ip:
                    hit_ip, hit_port, method = ip, p, 'adb tcpip 服务'
                    break
                ip = self._wifi_try_setprop(p, ips, trace)
                if ip:
                    hit_ip, hit_port, method = ip, p, 'setprop + ctl.restart adbd'
                    break
                if p == 5555:
                    if self._wifi_enable_devopts(trace):
                        ip = self._wifi_try_tcpip(5555, ips, trace)
                        if ip:
                            hit_ip, method = ip, '无线调试开关 + adb tcpip'
                            break
                        ip = self._wifi_try_setprop(5555, ips, trace)
                        if ip:
                            hit_ip, method = ip, '无线调试开关 + setprop'
                            break
                    if root or su:
                        cmd = 'setprop persist.adb.tcp.port 5555'
                        trace.append('执行(高权限): %s' % cmd)
                        self._wifi_sh("su -c '%s' 2>&1" % cmd if su else cmd, 10)
                        self._wifi_restart_adbd(trace)
                        time.sleep(2)
                        ip = self._wifi_find_host(ips, 5555, trace)
                        if ip:
                            hit_ip, method = ip, 'persist.adb.tcp.port(高权限)'
                            break
                        self._wifi_wait_usb(8, trace)

            if not hit_ip:
                self._post(self.log, '所有路径均未成功，详见诊断日志：\n' + '\n'.join(trace), 'error')
                self._post(self.log, '无线 ADB 开启失败，请把日志发给作者定位', 'warn')
                return

            trace.append('命中路径: %s  地址: %s:%d' % (method, hit_ip, hit_port))
            # 自动切到无线连接
            conn = self._wifi_run(['connect', '%s:%d' % (hit_ip, hit_port)], timeout=25)
            cout = ((conn.stdout or '') + (conn.stderr or '')).strip()
            trace.append('connect 返回: %s' % self._wifi_oneline(cout))
            self._post(self.log, '\n'.join(trace), 'info')
            if 'connected to' in cout.lower() and 'cannot' not in cout.lower():
                self._post(self._wifi_ip_var.set, hit_ip)
                self._post(self._wifi_port_var.set, str(hit_port))
                self.log('无线 ADB 已开启：%s:%d（%s）' % (hit_ip, hit_port, method), 'success')
                self._post(self.refresh_devices)
            else:
                self._post(self._wifi_ip_var.set, hit_ip)
                self._post(self._wifi_port_var.set, str(hit_port))
                self.log('端口已开启，自动连接未成功，请点「连接」或手动填 %s:%d' % (hit_ip, hit_port), 'warn')

        self._run_bg('无线调试下发', task)

    # ==================== APK 签名（与手机版工具箱同款逻辑） ====================
    def _sign_platform_info(self):
        """返回当前选中平台的 (id, 名称, 序列号, keystore 目录名)。"""
        pid = self._sign_platform.get() if hasattr(self, '_sign_platform') else 'wt'
        for item in self.SIGN_PLATFORMS:
            if item[0] == pid:
                return item
        return self.SIGN_PLATFORMS[0]

    def _on_sign_source_changed(self):
        """切换密钥来源。

        · 平台固定签名 -> 显示五个平台单选，证书由内置签名文件决定；
        · 自定义签名   -> 隐藏平台单选，改成手填证书序列号。
        """
        source = self._sign_source.get() if hasattr(self, '_sign_source') else 'platform'
        is_platform = (source == 'platform')
        if hasattr(self, 'sign_platform_box'):
            if is_platform:
                self.sign_platform_box.pack(fill='x')
                self.sign_custom_box.pack_forget()
            else:
                self.sign_custom_box.pack(fill='x')
                self.sign_platform_box.pack_forget()

    def _on_sign_platform_changed(self):
        """平台固定签名模式下序列号由证书决定，这里无需额外处理。"""
        return

    def _sign_serial_value(self):
        """返回本次签名要写入的证书序列号。

        平台固定签名 -> 取所选平台的固定序列号；
        自定义签名   -> 取手填的十六进制序列号（空则返回空）。
        """
        source = self._sign_source.get() if hasattr(self, '_sign_source') else 'platform'
        if source == 'platform':
            _pid, _name, serial, _dir = self._sign_platform_info()
            return serial
        raw = (self.sign_custom_var.get() or '').strip() if hasattr(self, 'sign_custom_var') else ''
        return raw.replace(' ', '').replace(':', '')

    def pick_sign_apk(self):
        """选择要签名的 APK；解析包名与版本后回显。"""
        try:
            path = filedialog.askopenfilename(
                title='选择要签名的 APK', filetypes=[('APK 安装包', '*.apk')])
        except Exception as e:
            self.log(f'打开文件对话框失败：{e}', 'error')
            return
        if not path:
            return
        pkg, ver, vc = parse_apk_manifest(path)
        self._sign_apk = path
        self._sign_pkg = pkg
        name = os.path.basename(path)
        try:
            size_mb = os.path.getsize(path) / 1024 / 1024
        except OSError:
            size_mb = 0
        self.sign_file_label.configure(text=f'{name} · {size_mb:.1f} MB')
        detail = f'包名 {pkg or "未知"}'
        if ver:
            detail += f'    版本 {ver}' + (f' (vc{vc})' if vc else '')
        self.sign_info_label.configure(text=detail)
        self.sign_result_label.configure(text='')
        self.log(f'已选择待签名安装包：{name}', 'info')

    def _sign_target_dir(self):
        """签名产物目录：与源 APK 同目录，便于用户直接取用。"""
        if self._sign_apk:
            return os.path.dirname(os.path.abspath(self._sign_apk))
        return os.path.join(os.path.expanduser('~'), 'Desktop')

    def _do_sign(self):
        """真正执行签名；返回输出文件路径，失败抛异常。"""
        src = self._sign_apk
        source = self._sign_source.get()
        pid, pname, platform_serial, ks_dir = self._sign_platform_info()

        base = os.path.splitext(os.path.basename(src))[0]
        dst = os.path.join(self._sign_target_dir(), base + '-signed.apk')
        # 同名旧产物先清掉，避免半成品被当成结果
        try:
            if os.path.exists(dst):
                os.remove(dst)
        except OSError:
            pass

        keystore_dir = None
        if source == 'platform':
            ks_path = os.path.join(self.base_dir, 'keystore', ks_dir)
            if not os.path.isfile(os.path.join(ks_path, 'private.pk8')):
                raise apk_sign.ApkSignError(
                    f'缺少 {pname} 平台的固定签名文件：{ks_path}')
            keystore_dir = ks_path
            serial_hex = platform_serial
            mode_text = f'{pname} · 固定密钥'
        else:
            serial_hex = self._sign_serial_value()
            if not serial_hex:
                raise apk_sign.ApkSignError(
                    '请先填写自定义证书序列号（十六进制）')
            mode_text = '自定义签名'

        self.log(f'开始签名 {os.path.basename(src)}（{mode_text}）…', 'info')
        result = apk_sign.resign(
            src, dst, serial_hex,
            progress=lambda text: self.log('  ' + text, 'muted'),
            keystore_dir=keystore_dir)
        self._signed_apk = dst
        self.log(f'签名完成：{os.path.basename(dst)}  '
                 f'{result["size"] / 1024 / 1024:.1f} MB  序列号 {result["serial"]}',
                 'success')
        return dst

    def start_sign(self):
        if not self._sign_apk:
            self._flash('请先浏览选择一个 APK')
            return
        if self._busy:
            self._flash('当前任务正在执行，请稍候')
            return

        def task():
            try:
                dst = self._do_sign()
            except Exception as e:
                self.log(f'签名失败：{e}', 'error')
                return
            self._post(self.sign_result_label.configure,
                       text=f'签名产物：{dst}\n可直接点「签名并安装」推到车机。')

        self._run_bg('APK 签名', task)

    def sign_and_install(self):
        """签名完成后直接推送到车机安装。"""
        if not self._sign_apk:
            self._flash('请先浏览选择一个 APK')
            return
        if not self._require_device('安装签名包'):
            return
        if self._busy:
            self._flash('当前任务正在执行，请稍候')
            return

        def task():
            try:
                dst = self._do_sign()
            except Exception as e:
                self.log(f'签名失败：{e}', 'error')
                return
            remote = '/storage/emulated/0/' + os.path.basename(dst)
            try:
                self.log('正在推送签名包到车机…', 'info')
                if not self.adb_push(dst, remote):
                    self.log('推送失败，安装中止', 'error')
                    return
                self._pm_install(remote, self._sign_pkg or '签名包', self._sign_pkg)
                self.adb_command(f'rm {remote}', need_shell=True, hide_output=True)
            finally:
                try:
                    os.remove(dst)
                except OSError:
                    pass

        self._run_bg('签名并安装', task)

    # ==================== 云端商店（与手机版同款逻辑） ====================
    @staticmethod
    def _cloud_manifest_from_payload(payload):
        """把签名清单的 payload 转成 cloud_apk 能用的清单结构。"""
        files = {}
        for name, entry in ((payload or {}).get('files') or {}).items():
            try:
                nonce = bytes.fromhex(str(entry.get('nonce') or ''))
            except Exception:
                nonce = b''
            files[name] = {
                'object': entry.get('object') or name,
                'size': int(entry.get('size') or 0),
                'sha256': str(entry.get('sha256') or ''),
                'nonce': nonce,
            }
        return {
            'version': 1,
            'base_url': str((payload or {}).get('base_url') or ''),
            'alt_base_url': '',
            'files': files,
        }

    def refresh_cloud_list(self):
        # 必须先选车型平台：清单按平台前缀过滤，没选平台拉到的内容是错的
        if not self._platform_prefix():
            self.log('请先在右侧「系统平台」选择车型平台，再拉取云端清单', 'warn')
            self._flash('请先选择车型平台')
            try:
                self.cloud_status.configure(text='请先选择车型平台，再刷新清单')
            except Exception:
                pass
            return
        # StringVar 只能在主线程读，先取平台前缀再进后台线程
        prefix = self._platform_prefix()
        platform_name = self.system_var.get() or '全部平台'

        def task():
            self.log('正在拉取云端商店清单…', 'info')
            try:
                payload = cloud_remote.fetch_remote_manifest(timeout=20)
            except Exception as e:
                self.log(f'云端清单拉取失败：{e}', 'error')
                self._post(self.cloud_status.configure,
                           text='拉取失败，请检查网络后重试')
                return
            items = []
            for name, entry in (payload.get('files') or {}).items():
                if prefix and not name.startswith(prefix + '-'):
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
            self._cloud_payload = payload
            self._post(self._show_cloud_items, items, platform_name)
            self.log(f'云端清单已更新：{len(items)} 个应用', 'success')
            if not self._licensed:
                # 清单可以随便看，真正下载安装才需要授权
                self.log('未激活：清单可查看，下载安装需要授权激活', 'warn')

        self._run_bg('刷新云端清单', task)

    def _show_cloud_items(self, items, platform_name=''):
        self._cloud_items = items
        self._cloud_selected = None
        self._refresh_cloud_filters(items)
        self._render_cloud_cards()
        suffix = '' if self._licensed else ' · 未激活，下载安装需授权'
        self.cloud_status.configure(
            text=f'共 {len(items)} 个应用（当前平台 {platform_name or "全部"}）{suffix}')

    def install_cloud_app(self, skip_check=False):
        if not skip_check and not self._require_license('install_cloud_app'):
            return
        if not getattr(self, '_cloud_items', None):
            self._flash('请先刷新云端清单')
            return
        sel = getattr(self, '_cloud_selected', None)
        if sel is None:
            self._flash('请先点选一个应用卡片')
            return
        items = self._cloud_visible_items()
        if sel < 0 or sel >= len(items):
            self._flash('请先点选一个应用卡片')
            return
        self._install_cloud_entry(items[sel])

    def install_cloud_store(self, skip_check=False):
        """云端商店安装入口（已停用）。"""
        messagebox.showinfo('提示', '该功能暂不可用。')

    def _install_cloud_entry(self, item):
        if not self._require_device('云端安装'):
            return
        payload = getattr(self, '_cloud_payload', None)
        if not payload:
            self._flash('请先刷新云端清单')
            return
        name = item['file']
        # 云端文件名可能带中文，推送前换成安全名，避免车机侧路径异常
        safe = re.sub(r'[^A-Za-z0-9._-]', '_', name) or 'app.apk'
        manifest = cloud_apk.use_r2_source(self._cloud_manifest_from_payload(payload))

        def task():
            self.log(f"正在下载 {item['title']}"
                     f"（{item['size'] / 1024 / 1024:.1f} MB）…", 'info')
            temp_dir = tempfile.mkdtemp(prefix='diplay_cloud_')
            temp_apk = os.path.join(temp_dir, safe)
            remote = f'/storage/emulated/0/{safe}'
            last_pct = [-10]

            def on_progress(done, total):
                pct = 100 if total <= 0 else int(done * 100 / total)
                if pct >= last_pct[0] + 20 or done >= total:
                    last_pct[0] = pct - (pct % 20)
                    self.log(f'下载进度：{pct}%', 'muted')

            try:
                cloud_apk.download_apk(manifest, name, temp_apk,
                                       progress=on_progress, license_key=load_license_code())
                if not self.adb_push(temp_apk, remote):
                    self.log('推送失败，安装中止', 'error')
                    return
                try:
                    os.remove(temp_apk)
                except OSError:
                    pass
                self._pm_install(remote, item['title'], item.get('package') or '')
                self.adb_command(f'rm {remote}', need_shell=True, hide_output=True)
            except Exception as e:
                self.log(f'云端安装失败：{e}', 'error')
            finally:
                shutil.rmtree(temp_dir, ignore_errors=True)

        self._run_bg('云端安装', task)

    # ==================== ADB 终端 ====================
    def _append_terminal(self, text, level='info'):
        if threading.current_thread() is not threading.main_thread():
            self._queue.put(('call', self._append_terminal, (text, level)))
            return
        colors = {
            'info': '#3B4C63', 'muted': '#8A9AAF', 'success': THEME['success'],
            'warn': THEME['warn'], 'error': THEME['danger'],
        }
        try:
            self.terminal_text.configure(state='normal')
            self.terminal_text.insert('end', str(text).rstrip() + '\n',
                                      colors.get(level, colors['info']))
            self.terminal_text.see('end')
            self.terminal_text.configure(state='disabled')
        except Exception as e:
            print('终端输出失败:', e)

    def send_terminal_command(self):
        cmd = self._term_var.get().strip()
        if not cmd:
            return
        self._term_var.set('')
        self.run_terminal_command(cmd)

    def run_terminal_command(self, cmd):
        cmd = str(cmd or '').strip()
        if not cmd:
            return
        if not self._require_device('执行命令'):
            return
        self._append_terminal(f'$ {cmd}', 'muted')

        def task():
            try:
                result = self._run_adb(['shell', cmd], input_text='adb36987\n',
                                       timeout=60)
            except subprocess.TimeoutExpired:
                self._append_terminal('命令执行超时', 'error')
                return
            except Exception as e:
                self._append_terminal(f'执行失败：{e}', 'error')
                return
            out = (result.stdout or '').rstrip()
            err = (result.stderr or '').rstrip()
            if out:
                self._append_terminal(out, 'info')
            if err:
                self._append_terminal(err, 'error')
            self._append_terminal(f'[exit {result.returncode}]', 'muted')

        threading.Thread(target=task, daemon=True).start()

    # ---------- 应用导出（地图 / 音乐类系统应用）----------
    # 包名关键词按优先级从高到低，命中第一个就算
    MAP_PACKAGE_HINTS = (
        'com.autonavi.minimap', 'com.amap.android', 'com.baidu.BaiduMap',
        'com.tencent.tencentmap', 'com.baidu.map', 'com.sogou.map',
        'map.baidu', 'amap', 'autonavi', 'baidumap', 'tencentmap',
        'navinfo', 'mapbar',
    )
    MUSIC_PACKAGE_HINTS = (
        'com.tencent.qqmusic', 'com.netease.cloudmusic',
        'com.kugou.android.lite', 'com.ximalaya', 'com.kuwo.player',
        'com.luna.biz', 'qqmusic', 'netease', 'kugou', 'ximalaya', 'kuwo',
        'music', 'audio',
    )

    def export_map_music_apps(self):
        """把车机上的地图、音乐类系统应用导出到工具箱所在目录。"""
        if not self._require_device('导出应用'):
            return

        def task():
            self.log('正在读取车机系统应用列表…', 'info')
            paths = self._system_app_paths()
            if not paths:
                self.log('车机上没有读到系统应用列表', 'error')
                return
            self.log(f'共扫描到 {len(paths)} 个系统应用', 'muted')

            targets = self._pick_map_music_packages(paths)

            if not targets:
                self.log('没有可导出的地图 / 音乐应用', 'warn')
                return

            out_dir = self.base_dir
            self.log(f'开始导出到：{out_dir}', 'info')
            for label, pkg in targets:
                remote = paths.get(pkg) or self._package_apk_path(pkg)
                if not remote:
                    self.log(f'{label}应用 {pkg} 找不到 APK 路径，跳过', 'warn')
                    continue
                local = os.path.join(out_dir, '%s.apk' % pkg)
                try:
                    res = self._run_adb(['pull', remote, local], timeout=600)
                except Exception as e:
                    self.log(f'{label}应用 {pkg} 导出失败：{e}', 'error')
                    continue
                out = ((res.stdout or '') + (res.stderr or '')).strip()
                if res.returncode == 0 and os.path.exists(local):
                    size = os.path.getsize(local) / 1024 / 1024
                    self.log(f'{label}应用已导出：{pkg}（{size:.1f} MB）', 'success')
                    self._append_terminal(f'{label}应用 {pkg} → {local}', 'success')
                else:
                    self.log(f'{label}应用 {pkg} 导出失败：'
                             f'{out[:120] or "未知错误"}', 'error')
                    try:
                        if os.path.exists(local):
                            os.remove(local)
                    except OSError:
                        pass

        self._run_bg('导出应用', task)

    def _pick_map_music_packages(self, paths):
        """从系统应用列表里挑一个地图包、一个音乐包。返回 [(类别, 包名)]。"""
        targets = []
        for label, hints in (('地图', self.MAP_PACKAGE_HINTS),
                             ('音乐', self.MUSIC_PACKAGE_HINTS)):
            pkg = ''
            for hint in hints:
                low = hint.lower()
                for name in sorted(paths):
                    if low in name.lower():
                        pkg = name
                        break
                if pkg:
                    break
            if not pkg:
                self.log(f'没有找到{label}类应用', 'warn')
                continue
            targets.append((label, pkg))
        return targets

    def _system_app_paths(self):
        """车机系统应用：包名 → APK 路径。"""
        paths = {}
        try:
            result = self._run_adb(
                ['shell', 'pm', 'list', 'packages', '-s', '-f'],
                input_text='adb36987\n', timeout=60)
        except Exception:
            return paths
        for line in (result.stdout or '').splitlines():
            line = line.strip()
            if not line.startswith('package:'):
                continue
            body = line[len('package:'):]
            if '=' not in body:
                continue
            path, pkg = body.rsplit('=', 1)
            pkg = pkg.strip()
            if pkg:
                paths.setdefault(pkg, path.strip())
        if not paths:
            # 少数 ROM 不支持 -f，退回不带路径的列表
            try:
                result = self._run_adb(['shell', 'pm', 'list', 'packages', '-s'],
                                       input_text='adb36987\n', timeout=60)
                for line in (result.stdout or '').splitlines():
                    line = line.strip()
                    if line.startswith('package:'):
                        pkg = line.split(':')[-1].strip()
                        if pkg:
                            paths.setdefault(pkg, '')
            except Exception:
                pass
        return paths

    def _package_apk_path(self, pkg):
        """取某个包的 APK 路径（pm path）。"""
        try:
            result = self._run_adb(['shell', 'pm', 'path', pkg],
                                   input_text='adb36987\n', timeout=30)
        except Exception:
            return ''
        for line in (result.stdout or '').splitlines():
            line = line.strip()
            if line.startswith('package:'):
                return line[len('package:'):].strip()
        return ''

    def _run_bg(self, title, fn):
        """后台任务；不强制切走当前页签。"""
        if self._busy:
            self._flash('当前任务正在执行，请稍候')
            return False
        self._set_busy(True)

        def worker():
            try:
                fn()
            except Exception as e:
                self.log(f'{title}异常：{e}', 'error')
            finally:
                self._post(self._set_busy, False)

        threading.Thread(target=worker, daemon=True).start()
        return True

    # ---------- 技术支持 ----------
    def check_update(self):
        """在线更新检查（已停用）。"""
        self._append_log('检查更新：当前版本 v4.1', 'info')
        messagebox.showinfo('检查更新', '当前版本 v4.1')

    def show_support(self):
        if self._support is not None:
            try:
                self._support.lift()
                return
            except Exception:
                self._support = None
        self._support = SupportDialog(self)

    # ---------- 兼容旧接口 ----------
    def show_welcome_message(self):
        self._build_guide()


def wrap_cjk(text, max_units=72):
    """按显示宽度换行：中文按 2 列、英文按 1 列"""
    lines, cur, units = [], '', 0
    for ch in text:
        u = 2 if unicodedata.east_asian_width(ch) in ('W', 'F') else 1
        if units + u > max_units and cur:
            idx = cur.rfind(' ')
            if idx >= 0 and idx > len(cur) * 0.45:
                left, right = cur[:idx], cur[idx + 1:]
                lines.append(left)
                cur = right
                units = sum(2 if unicodedata.east_asian_width(c) in ('W', 'F') else 1
                            for c in cur)
            else:
                lines.append(cur)
                cur = ''
                units = 0
        if units == 0 and ch == ' ':
            continue
        cur += ch
        units += u
    if cur:
        lines.append(cur)
    return lines


# ============================ 平台选择弹层 ============================
class PlatformPopup(tk.Toplevel):
    """车型平台选择弹层。

    自绘的无边框浮层（不是系统菜单），列出五个平台，
    每行带平台图标、名称与说明，选中行高亮。
    """

    # (平台名, 文件名前缀, 说明)
    ITEMS = (
        ('梧桐', 'wt', '梧桐座舱 · 通用车机'),
        ('飞鱼', 'fy', '飞鱼座舱 · 通用车机'),
        ('一代CS75P', 'cs75p', '长安 CS75 Plus 一代'),
        ('UNI-T基础款', 'unit', 'UNI-T 基础款'),
        ('CS55PLUS蓝鲸版', '55p', '长安 CS55 PLUS 蓝鲸版'),
    )

    def __init__(self, app):
        super().__init__(app.master)
        self.app = app
        self.w = S(300)
        self.row_h = S(42)
        self.h = S(40) + len(self.ITEMS) * self.row_h + S(8)
        self.key_color = '#EEF3FA'

        self.overrideredirect(True)
        try:
            self.attributes('-topmost', True)
            self.attributes('-transparentcolor', self.key_color)
        except Exception:
            pass
        self.configure(bg=self.key_color)

        x = app.seg_system.canvas.winfo_rootx() + app.seg_system.x
        y = (app.seg_system.canvas.winfo_rooty()
             + app.seg_system.y + app.seg_system.h + S(6))
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        if y + self.h > sh - S(40):
            y = app.seg_system.canvas.winfo_rooty() - self.h - S(6)
        x = max(S(8), min(x, sw - self.w - S(8)))
        self.geometry(f"{self.w}x{self.h}+{x}+{y}")

        self.canvas = tk.Canvas(self, width=self.w, height=self.h,
                                bg=self.key_color, highlightthickness=0, bd=0)
        self.canvas.pack(fill='both', expand=True)
        self.ui = CanvasUI(self.canvas)
        img = rounded_image(self.w, self.h, S(14), fill='#FFFFFF', border='#DCE7F5')
        self.canvas.create_image(0, 0, anchor='nw', image=self.ui.photo(img))

        draw_text(self.canvas, 16, 20, '选择车型平台', 8.6, THEME['text'],
                  bold=True, anchor='w')
        draw_text(self.canvas, self.w - 16, 20, '按车机系统选择', 7.6,
                  THEME['dim'], anchor='e')

        cur = app.system_var.get()
        top = S(38)
        for i, (name, prefix, desc) in enumerate(self.ITEMS):
            row_y = top + i * self.row_h
            selected = (name == cur)
            if selected:
                sel = rounded_image(self.w - S(16), self.row_h - S(4), S(10),
                                    fill='#EAF2FF', border='#C7DDFF')
                self.canvas.create_image(S(8), row_y, anchor='nw', image=self.ui.photo(sel))
                put_icon(self.canvas, self.ui, 26, row_y + (self.row_h - S(4)) / 2,
                         15, 'car', THEME['accent'])
            else:
                put_icon(self.canvas, self.ui, 26, row_y + (self.row_h - S(4)) / 2,
                         15, 'car', '#A9BACE')
            draw_text(self.canvas, 42, row_y + S(11), name, 8.8,
                      THEME['text'] if selected else '#4A5D76', bold=True, anchor='w')
            draw_text(self.canvas, 42, row_y + S(25), desc, 7.4,
                      THEME['muted'] if selected else THEME['dim'], anchor='w')
            if selected:
                put_icon(self.canvas, self.ui, self.w - 26,
                         row_y + (self.row_h - S(4)) / 2, 13, 'check', THEME['accent'])
            # 分隔线
            if i < len(self.ITEMS) - 1:
                self.canvas.create_line(S(16), row_y + self.row_h - S(2),
                                        self.w - S(16), row_y + self.row_h - S(2),
                                        fill='#EDF2F8')
            # 整行热区
            tag = 'row%d' % i
            hit = self.canvas.create_rectangle(
                S(8), row_y, self.w - S(8), row_y + self.row_h - S(4),
                fill='', outline='', tags=tag)
            self.canvas.tag_bind(tag, '<Button-1>',
                                 lambda e, n=name: self._pick(n))
            self.canvas.tag_bind(tag, '<Enter>',
                                 lambda e, t=tag: self.canvas.itemconfigure(
                                     t, fill='#F3F8FF'))
            self.canvas.tag_bind(tag, '<Leave>',
                                 lambda e, t=tag: self.canvas.itemconfigure(
                                     t, fill=''))

        self.bind('<Escape>', lambda e: self.close())
        self.bind('<Button-1>', self._maybe_close)
        self.bind('<FocusOut>', self._focus_out)
        self.after(30, self._activate)

    def _activate(self):
        try:
            self.grab_set()
            self.focus_force()
        except Exception:
            pass

    def _focus_out(self, event=None):
        self.after(120, self._check_focus)

    def _check_focus(self):
        try:
            if not self.focus_displayof():
                self.close()
        except Exception:
            pass

    def _maybe_close(self, event=None):
        try:
            px, py = self.winfo_pointerxy()
            x0, y0 = self.winfo_rootx(), self.winfo_rooty()
            if not (x0 <= px <= x0 + self.w and y0 <= py <= y0 + self.h):
                self.close()
        except Exception:
            pass

    def _pick(self, name):
        self.app.set_system(name)
        self.close()

    def close(self):
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.app._platform_popup = None
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass


# ============================ 设备下拉弹层 ============================
class DevicePopup(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.master)
        self.app = app
        self.w = S(288)
        self.row_h = S(36)
        n = max(1, len(app.devices))
        self.h = S(34) + n * self.row_h + S(6 + 34 + 8)
        self.key_color = '#EEF3FA'

        self.overrideredirect(True)
        try:
            self.attributes('-topmost', True)
            self.attributes('-transparentcolor', self.key_color)
        except Exception:
            pass
        self.configure(bg=self.key_color)

        x = app.select_field.winfo_rootx()
        y = app.select_field.winfo_rooty() + app.select_field.winfo_height() + S(6)
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        if y + self.h > sh - S(40):
            y = app.select_field.winfo_rooty() - self.h - S(6)
        x = max(S(8), min(x, sw - self.w - S(8)))
        self.geometry(f"{self.w}x{self.h}+{x}+{y}")

        self.canvas = tk.Canvas(self, width=self.w, height=self.h,
                                bg=self.key_color, highlightthickness=0, bd=0)
        self.canvas.pack(fill='both', expand=True)
        self.ui = CanvasUI(self.canvas)
        img = rounded_image(self.w, self.h, S(12), fill='#FFFFFF', border='#DCE7F5')
        self.canvas.create_image(0, 0, anchor='nw', image=self.ui.photo(img))

        draw_text(self.canvas, 14, 20, '选择设备', 7.8, THEME['muted'], anchor='w')
        draw_text(self.canvas, 274, 20, f'{len(app.devices)} 台', 7.8,
                  THEME['dim'], anchor='e')

        rows_y = S(32)
        if app.devices:
            for i, did in enumerate(app.devices):
                row_y = rows_y + i * self.row_h
                UIButton(self.ui, S(6), row_y, S(276), self.row_h - S(2), did,
                         command=lambda d=did: self._pick(d), style='row',
                         icon='phone', icon_size=13, font_pt=8.6, radius=S(8),
                         align='left', pad=S(10), family='Consolas')
        else:
            y0 = rows_y + S(6)
            draw_text(self.canvas, 14, y0 + S(8), '未检测到设备', 8.8,
                      THEME['muted'], anchor='w')
            draw_text(self.canvas, 14, y0 + S(26), '请连接车机后重新扫描', 7.8,
                      THEME['dim'], anchor='w')

        foot_y = S(32) + n * self.row_h + S(6)
        UIButton(self.ui, S(6), foot_y, S(276), S(32), '重新扫描设备',
                 command=self._rescan, style='row', icon='refresh',
                 icon_size=12, font_pt=8.4, radius=S(8), align='left', pad=S(10))

        self.bind('<Escape>', lambda e: self.close())
        self.bind('<Button-1>', self._maybe_close)
        self.bind('<FocusOut>', self._focus_out)
        self.after(30, self._activate)

    def _activate(self):
        try:
            self.grab_set()
            self.focus_force()
        except Exception:
            pass

    def _focus_out(self, event=None):
        self.after(120, self._check_focus)

    def _check_focus(self):
        try:
            if not self.focus_displayof():
                self.close()
        except Exception:
            pass

    def _maybe_close(self, event=None):
        try:
            px, py = self.winfo_pointerxy()
            x0, y0 = self.winfo_rootx(), self.winfo_rooty()
            if not (x0 <= px <= x0 + self.w and y0 <= py <= y0 + self.h):
                self.close()
        except Exception:
            pass

    def _pick(self, device_id):
        self.app.select_device(device_id)
        self.close()

    def _rescan(self):
        self.close()
        self.app.refresh_devices()

    def close(self):
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.app._popup = None
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass


# ============================ 技术支持弹窗 ============================
class SupportDialog(tk.Toplevel):
    def __init__(self, app):
        super().__init__(app.master)
        self.app = app
        self.W, self.H = S(420), S(520)
        self.title('技术支持')
        self.configure(bg=THEME['bg_bottom'])
        self.resizable(False, False)
        try:
            self.transient(app.master)
            self.grab_set()
        except Exception:
            pass
        set_window_icon(self, app.base_dir)
        center_window(self, self.W, self.H)

        self.canvas = tk.Canvas(self, width=self.W, height=self.H,
                                bg=THEME['bg_bottom'], highlightthickness=0, bd=0)
        self.canvas.pack(fill='both', expand=True)
        self.ui = CanvasUI(self.canvas)
        self.canvas.create_image(0, 0, anchor='nw',
                                 image=self.ui.photo(make_background(self.W, self.H)))
        paste_card(self.canvas, self.ui, 12, 12, 396, 496, 18)

        draw_text(self.canvas, 28, 24, '技术支持', 15.5, THEME['text'], bold=True)
        draw_text(self.canvas, 28, 54, 'DiPlay 安装工具箱 v4.1 · 免费使用', 8.3, THEME['muted'])
        UIButton(self.ui, S(378), S(22), S(28), S(28), '', command=self.close,
                 style='icon', icon='close', icon_size=12, radius=S(14))

        self.canvas.create_line(S(24), S(82), S(396), S(82), fill=THEME['line'])

        # 二维码
        qr = self._load_qr(S(190))
        if qr is not None:
            paste_round(self.canvas, self.ui, 106, 96, 208, 208, 14,
                        fill='#FFFFFF', border='#E6EEF8')
            self.canvas.create_image(S(115), S(105), anchor='nw',
                                     image=self.ui.photo(qr))
        else:
            paste_round(self.canvas, self.ui, 106, 96, 208, 208, 14,
                        fill='#FFFFFF', border='#E6EEF8')
            draw_text(self.canvas, 210, 190, '二维码未找到', 9.5, '#445066', anchor='center')
            draw_text(self.canvas, 210, 212, '（donate.png）', 8, '#7A8598', anchor='center')

        draw_text(self.canvas, 210, 330, '抖音 · 智能化小安', 11.5,
                  THEME['text'], bold=True, anchor='center')
        draw_text(self.canvas, 210, 356, '扫码支持作者，获取最新版本与使用帮助',
                  8.2, THEME['muted'], anchor='center')

        link = self.canvas.create_text(S(210), S(386), anchor='center',
                                       text='DiPlay 安装工具箱',
                                       fill=THEME['accent'], font=F(8.7))
        bbox = self.canvas.bbox(link)
        underline = self.canvas.create_line(bbox[0], bbox[3] + S(1), bbox[2], bbox[3] + S(1),
                                            fill='#AFC9EA')
        for item in (link, underline):
            self.canvas.tag_bind(item, '<Button-1>',
                                 lambda e: None)
            self.canvas.tag_bind(item, '<Enter>', lambda e: self.canvas.configure(cursor='hand2'))
            self.canvas.tag_bind(item, '<Leave>', lambda e: self.canvas.configure(cursor=''))

        draw_text(self.canvas, 210, 412, '本工具箱完全免费 · 若付费购买，请立即申请退款',
                  8.2, THEME['warn'], anchor='center')

        UIButton(self.ui, S(130), S(444), S(160), S(38), '我知道了',
                 command=self.close, style='primary', font_pt=9.3, bold=True,
                 radius=S(19))

        self.bind('<Escape>', lambda e: self.close())
        self.protocol('WM_DELETE_WINDOW', self.close)

    def _load_qr(self, size):
        try:
            path = os.path.join(self.app.base_dir, 'donate.png')
            if not os.path.exists(path):
                return None
            img = Image.open(path).convert('RGB')
            # 原图带灰色底，清理为纯白，避免在浅色卡片上出现灰块
            gray = img.convert('L')
            mask = gray.point(lambda v: 255 if 118 <= v <= 215 else 0)
            img = Image.composite(Image.new('RGB', img.size, (255, 255, 255)), img, mask)
            img = img.resize((size, size), RESAMPLE)
            return img
        except Exception as e:
            print('二维码加载失败:', e)
            return None

    def close(self):
        try:
            self.grab_release()
        except Exception:
            pass
        try:
            self.app._support = None
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass


if __name__ == "__main__":
    _cli_exit = cli_mode()
    if _cli_exit is not None:
        sys.exit(_cli_exit)
    # 2026-12-10：只有「云端商店」需要授权激活（DiPlay 应用商店不需要），
    # 授权门禁下沉到下载安装动作，主界面不再整屏拦截。
    app_root = tk.Tk()
    ADBToolBox(app_root)
    app_root.mainloop()
