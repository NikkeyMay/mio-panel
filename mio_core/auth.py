# -*- coding: utf-8 -*-
"""澪 · 本地 PIN 认证（替代 YubiKey）。

设计取舍：
- 只存 PBKDF2-HMAC-SHA256 派生值 + 随机盐，不存明文
- 连续错误 5 次锁 60 秒，之后每错一次翻倍（上限 30 分钟）
- PIN 只保护「管理员模式」，日常聊天不需要
"""
from __future__ import annotations

import hashlib
import json
import secrets
import time

from .config import AUTH_FILE, ensure_dirs

ITERATIONS = 200_000
MIN_LEN = 4
MAX_LEN = 12
FREE_TRIES = 5
BASE_LOCK = 60
MAX_LOCK = 1800


def _load() -> dict:
    if AUTH_FILE.exists():
        try:
            return json.loads(AUTH_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def _save(data: dict) -> None:
    ensure_dirs()
    AUTH_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _derive(pin: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode("utf-8"), salt, ITERATIONS).hex()


def has_pin() -> bool:
    return bool(_load().get("hash"))


def set_pin(pin: str) -> dict:
    pin = (pin or "").strip()
    if not pin.isdigit():
        return {"ok": False, "error": "PIN 只能是数字"}
    if not (MIN_LEN <= len(pin) <= MAX_LEN):
        return {"ok": False, "error": "PIN 长度要在 %d~%d 位之间" % (MIN_LEN, MAX_LEN)}
    salt = secrets.token_bytes(16)
    _save({"salt": salt.hex(), "hash": _derive(pin, salt), "iterations": ITERATIONS,
           "pin_len": len(pin), "failures": 0, "locked_until": 0})
    return {"ok": True}


def locked_for() -> int:
    data = _load()
    left = int(data.get("locked_until", 0) or 0) - int(time.time())
    return max(0, left)


def verify_pin(pin: str) -> dict:
    data = _load()
    if not data.get("hash"):
        return {"ok": False, "error": "还没设置 PIN", "need_setup": True}
    left = locked_for()
    if left > 0:
        return {"ok": False, "error": "已锁定，%d 秒后再试" % left, "locked": left}

    salt = bytes.fromhex(data.get("salt", ""))
    if secrets.compare_digest(_derive((pin or "").strip(), salt), data.get("hash", "")):
        data["failures"] = 0
        data["locked_until"] = 0
        _save(data)
        return {"ok": True}

    failures = int(data.get("failures", 0)) + 1
    data["failures"] = failures
    if failures >= FREE_TRIES:
        over = failures - FREE_TRIES
        lock = min(MAX_LOCK, BASE_LOCK * (2 ** over))
        data["locked_until"] = int(time.time()) + lock
        _save(data)
        return {"ok": False, "error": "PIN 错误，已锁定 %d 秒" % lock, "locked": lock}
    _save(data)
    return {"ok": False, "error": "PIN 错误，还能试 %d 次" % (FREE_TRIES - failures)}


def clear_pin() -> dict:
    data = _load()
    data.pop("hash", None)
    data.pop("salt", None)
    _save(data)
    return {"ok": True}
