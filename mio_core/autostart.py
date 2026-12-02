# -*- coding: utf-8 -*-
"""澪 · 开机自启（写注册表 HKCU\\...\\Run）。"""
from __future__ import annotations

import sys
from pathlib import Path

from .config import ROOT

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "MioPanel"


def _target() -> str:
    """自启要执行的目标：打包后是 exe，源码模式是启动脚本。"""
    if getattr(sys, "frozen", False):
        return '"%s"' % sys.executable
    bat = ROOT / "启动澪.bat"
    if bat.exists():
        return '"%s"' % bat
    return '"%s" "%s"' % (sys.executable, ROOT / "server.py")


def is_enabled() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            val, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return bool(val)
    except FileNotFoundError:
        return False
    except Exception:
        return False


def set_enabled(on: bool) -> dict:
    if sys.platform != "win32":
        return {"ok": False, "error": "只支持 Windows"}
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if on:
                winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, _target())
            else:
                try:
                    winreg.DeleteValue(key, VALUE_NAME)
                except FileNotFoundError:
                    pass
        return {"ok": True, "enabled": on, "target": _target()}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}
