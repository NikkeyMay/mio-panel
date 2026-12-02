# -*- coding: utf-8 -*-
"""澪 · 系统托盘。

菜单：打开面板 / 开机自启 / 退出。
pystray 缺失时静默降级（不影响主程序）。
"""
from __future__ import annotations

import threading
import webbrowser
from pathlib import Path

from . import autostart
from .config import BUNDLE, ROOT


def _icon_image():
    from PIL import Image

    for name in ("icon.png", "icon.ico"):
        p = BUNDLE / "ui" / name
        if p.exists():
            return Image.open(p)
    img = Image.new("RGBA", (64, 64), (20, 70, 80, 255))
    return img


def start(url_getter) -> bool:
    """在后台线程里跑托盘。返回是否启动成功。"""
    try:
        import pystray
    except Exception:
        return False

    try:
        image = _icon_image()
    except Exception:
        return False

    state = {"quit": None}

    def open_panel(icon=None, item=None):
        try:
            webbrowser.open(url_getter())
        except Exception:
            pass

    def toggle_autostart(icon=None, item=None):
        autostart.set_enabled(not autostart.is_enabled())

    def quit_app(icon=None, item=None):
        try:
            icon.stop()
        except Exception:
            pass
        if state["quit"]:
            state["quit"]()

    menu = pystray.Menu(
        pystray.MenuItem("打开面板", open_panel, default=True),
        pystray.MenuItem("开机自启", toggle_autostart,
                         checked=lambda item: autostart.is_enabled()),
        pystray.MenuItem("退出", quit_app),
    )
    icon = pystray.Icon("mio", image, "澪", menu)
    state["icon"] = icon

    def runner():
        try:
            icon.run()
        except Exception:
            pass

    threading.Thread(target=runner, daemon=True).start()
    return True, icon
