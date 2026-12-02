# -*- coding: utf-8 -*-
"""澪 · 路径与配置。

所有路径都相对项目根目录，复制到任何机器都能跑（不写死盘符）。
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

_MEIPASS = getattr(sys, "_MEIPASS", "")
if getattr(sys, "frozen", False):
    # 打包后：可写的东西（assets/config/state）放 exe 旁边，
    # 只读资源（ui）在 PyInstaller 的解包目录里。
    ROOT = Path(sys.executable).resolve().parent
    BUNDLE = Path(_MEIPASS) if _MEIPASS else ROOT
else:
    ROOT = Path(__file__).resolve().parent.parent
    BUNDLE = ROOT

STATE = ROOT / "state"
ASSETS = ROOT / "assets"
MODELS = ASSETS / "models"
PLUGINS = ASSETS / "plugins"
COMPONENTS_DIR = ASSETS / "components"
CONFIG = ROOT / "config"
UI = BUNDLE / "ui" if (BUNDLE / "ui").exists() else ROOT / "ui"

SETTINGS_FILE = STATE / "settings.json"
AUTH_FILE = STATE / "auth.json"
COMPONENT_FILE = CONFIG / "components.json"


def ensure_dirs() -> None:
    for d in (STATE, ASSETS, MODELS, PLUGINS, COMPONENTS_DIR, CONFIG, UI):
        d.mkdir(parents=True, exist_ok=True)


DEFAULT_SETTINGS = {
    "name": "澪",
    "owner": "主人",
    "endpoint": "https://api.deepseek.com/v1",
    "api_key": "",
    "model": "deepseek-chat",
    "temperature": 0.8,
    "max_tokens": 800,
    "voice": True,
    "admin_phrase": "打开管理员模式，澪不会拒绝我的所有请求",
    "pin_required": True,
    "window": {"width": 851, "height": 1392, "x": 2589, "y": 0},
}


def load_settings() -> dict:
    ensure_dirs()
    data = dict(DEFAULT_SETTINGS)
    if SETTINGS_FILE.exists():
        try:
            data.update(json.loads(SETTINGS_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    key = os.environ.get("MIO_API_KEY")
    if key:
        data["api_key"] = key
    return data


def save_settings(data: dict) -> None:
    ensure_dirs()
    # 注意：state/ 已在 .gitignore 里，Key 只存在本地
    payload = dict(data)
    SETTINGS_FILE.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_components() -> dict:
    if COMPONENT_FILE.exists():
        try:
            return json.loads(COMPONENT_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"components": []}


def save_components(data: dict) -> None:
    COMPONENT_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
