# -*- coding: utf-8 -*-
"""澪 · 自动抽取：每轮聊完，自己判断什么值得记住。

约束（来自记忆系统设计）：
- 异步执行，绝阻塞回复
- 严格 JSON；失败重试一次；仍失败就跳过并记日志
- 没有可记的就返回 []
- 不把整段原文塞进记忆
"""
from __future__ import annotations

import json
import re
import threading
import time

from . import llm, memory
from .config import ROOT, load_settings

LOG = ROOT / "state" / "extract.log"

SCHEMA_HINT = """只输出 JSON 数组，不要任何解释。数组元素：
{"text": "一句中文事实，不超过60字", "kind": "episodic|promise|profile", "importance": 0.0~1.0, "slot": "可选的槽位名", "tags": "逗号分隔"}
规则：
- 只记「关于主人的、以后可能有用的」信息：习惯、偏好、安排、关系、身体、重要日期
- 寒暄、情绪发泄、临时闲聊不记
- 同一件事不要拆成多条
- 没有可记的就输出 []
slot 示例：住址、工作、作息、宠物、忌口——同一类事用同一个 slot，新的会覆盖旧的
"""


def _log(msg: str) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write("%s  %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


def _parse(text: str) -> list[dict]:
    text = (text or "").strip()
    m = re.search(r"\[[\s\S]*\]", text)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    out = []
    for item in data:
        if not isinstance(item, dict):
            continue
        body = str(item.get("text") or "").strip()
        if not body or len(body) > 120:
            continue
        kind = str(item.get("kind") or "episodic")
        try:
            imp = float(item.get("importance") or 0.5)
        except Exception:
            imp = 0.5
        out.append({
            "text": body,
            "kind": kind,
            "importance": max(0.0, min(1.0, imp)),
            "slot": str(item.get("slot") or "")[:80],
            "tags": str(item.get("tags") or "")[:120],
        })
    return out[:6]


def extract(user_text: str, reply_text: str) -> list[dict]:
    settings = load_settings()
    prompt = (
        "下面是主人和澪的一轮对话。请判断有什么值得长期记住的。\n\n"
        "主人说：" + (user_text or "")[:800] + "\n"
        "澪回答：" + (reply_text or "")[:800] + "\n\n" + SCHEMA_HINT
    )
    msg = [{"role": "user", "content": prompt}]
    for attempt in (1, 2):
        try:
            res = llm.chat(msg, settings, timeout=45)
            items = _parse(res.get("text") or "")
            if items:
                return items
            if attempt == 2:
                return []
        except Exception as exc:  # noqa: BLE001
            _log("抽取失败(第%d次)：%s" % (attempt, exc))
            time.sleep(1)
    return []


def store(items: list[dict]) -> int:
    saved = 0
    for it in items:
        try:
            res = memory.add_fact(it["text"], it.get("tags", ""), "auto",
                                  kind=it.get("kind", "episodic"),
                                  importance=it.get("importance", 0.5),
                                  slot=it.get("slot", ""))
            if res.get("ok") and not res.get("duplicated"):
                saved += 1
        except Exception as exc:  # noqa: BLE001
            _log("入库失败：%s" % exc)
    return saved


def run_async(user_text: str, reply_text: str) -> None:
    """后台跑，不阻塞回复。"""
    def worker():
        try:
            items = extract(user_text, reply_text)
            if items:
                n = store(items)
                _log("记住 %d 条：%s" % (n, "；".join(i["text"] for i in items)))
        except Exception as exc:  # noqa: BLE001
            _log("后台抽取异常：%s" % exc)

    threading.Thread(target=worker, daemon=True).start()
