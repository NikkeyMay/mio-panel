# -*- coding: utf-8 -*-
"""澪 · 主动关心。

三类，都只在合适的时间窗触发，一天最多各一次，不会打扰：

    早安   07:00~10:30   今天还没说过
    晚安   22:00~23:59   今天聊过
    想念   连续 5 小时没说话，且当前在 10:00~22:00

状态记在 state/proactive.json，重启不会重复。
"""
from __future__ import annotations

import datetime as dt
import json
import time

from . import llm, memory
from .config import STATE, load_settings

STATE_FILE = STATE / "proactive.json"

MORNING = ("07:00", "10:30")
NIGHT = ("22:00", "23:59")
ACTIVE = ("10:00", "22:00")
IDLE_HOURS = 5.0
POKE_GAP_HOURS = 3.0


def _load() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save(data: dict) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _in(now: dt.datetime, span: tuple[str, str]) -> bool:
    h, m = map(int, span[0].split(":"))
    start = now.replace(hour=h, minute=m, second=0, microsecond=0)
    h2, m2 = map(int, span[1].split(":"))
    end = now.replace(hour=h2, minute=m2, second=59, microsecond=0)
    return start <= now <= end


def last_user_ts() -> int:
    try:
        with memory._conn() as conn:  # noqa: SLF001
            row = conn.execute(
                "SELECT MAX(ts) t FROM messages WHERE role='user'").fetchone()
        return int(row["t"] or 0)
    except Exception:
        return 0


def which(now: dt.datetime | None = None) -> str | None:
    """现在该不该主动说话，该说什么。"""
    settings = load_settings()
    if not settings.get("proactive", True):
        return None
    now = now or dt.datetime.now()
    data = _load()
    today = now.strftime("%Y-%m-%d")
    hour = now.hour
    last = last_user_ts()

    if _in(now, MORNING) and data.get("morning") != today:
        return "morning"
    if _in(now, NIGHT) and data.get("night") != today and last and (
            time.time() - last) < 14 * 3600:
        return "night"
    if _in(now, ACTIVE):
        idle_h = (time.time() - last) / 3600 if last else 99
        if idle_h >= IDLE_HOURS and time.time() - float(data.get("poke", 0)) > POKE_GAP_HOURS * 3600:
            return "miss"
    return None


def mark(kind: str) -> None:
    data = _load()
    now = dt.datetime.now()
    if kind == "morning":
        data["morning"] = now.strftime("%Y-%m-%d")
    elif kind == "night":
        data["night"] = now.strftime("%Y-%m-%d")
    else:
        data["poke"] = time.time()
    _save(data)


def _context() -> str:
    """给她一点素材：今天/近期的约定、记得的事。"""
    bits = []
    try:
        for f in memory.search_facts("今天 明天 最近 安排 约定", 3):
            bits.append(f["text"])
    except Exception:
        pass
    try:
        for r in memory.list_reminders(3):
            at = dt.datetime.fromtimestamp(r["due"]).strftime("%m-%d %H:%M")
            bits.append("%s 有提醒：%s" % (at, r["text"]))
    except Exception:
        pass
    return "\n".join("- " + b for b in bits) if bits else ""


FALLBACK = {
    "morning": "早，主人。今天也记得吃饭。",
    "night": "还不睡？该休息了，我把灯关了。",
    "miss": "（戳一下）好久没说话了，在忙吗？",
}

PROMPT = {
    "morning": "现在是早上 {clock}。主人可能刚起来。用一两句话主动跟他说点什么，"
               "自然、不用刻意煽情，可以提醒他吃早饭。",
    "night": "现在是晚上 {clock}。主动跟主人说一句，催他休息，语气亲一点但别腻。",
    "miss": "主人已经 {idle:.0f} 小时没跟你说话了。主动说一句，表达你想他/担心他，"
            "但不要抱怨或质问。",
}


def compose(kind: str, now: dt.datetime | None = None) -> str:
    now = now or dt.datetime.now()
    settings = load_settings()
    clock = now.strftime("%H:%M")
    idle = (time.time() - last_user_ts()) / 3600
    ctx = _context()
    prompt = PROMPT[kind].format(clock=clock, idle=idle)
    if ctx:
        prompt += "\n\n你可能记得这些，可以自然带一句（不相关就别提）：\n" + ctx
    prompt += "\n\n只输出要说的话，十五到四十个字，不要加引号，不要解释。"
    try:
        res = llm.chat([{"role": "user", "content": prompt}], settings, timeout=40)
        text = (res.get("text") or "").strip().strip('"“”')
        text = text.replace("\n", " ")[:120]
        if text:
            return text
    except Exception:
        pass
    return FALLBACK[kind]
