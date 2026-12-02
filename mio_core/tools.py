# -*- coding: utf-8 -*-
"""澪 · 可调用的工具。重点：她可以自己装组件。"""
from __future__ import annotations

import json
import urllib.request
from pathlib import Path

from . import components, memory, plugins
from .config import MODELS, ROOT


def _install_component(args: dict) -> dict:
    cid = str(args.get("id") or "").strip()
    if not cid:
        avail = ", ".join(c["id"] for c in components.registry())
        return {"ok": False, "error": "要装哪个？可选：%s" % avail}
    return components.install(cid)


def _list_components(args: dict) -> dict:
    return {"ok": True, "components": components.status()}


def _models(args: dict) -> dict:
    hits = list(MODELS.rglob("model3.json")) + list(MODELS.rglob("*.model3.json"))
    found = sorted({str(p.relative_to(ROOT)).replace("\\", "/") for p in hits})
    return {"ok": True, "models": found}


def _fetch(args: dict) -> dict:
    url = str(args.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "只支持 http/https"}
    req = urllib.request.Request(url, headers={"User-Agent": "mio/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            raw = r.read(600_000)
            text = raw.decode("utf-8", "replace")
        return {"ok": True, "text": text[:6000]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)}


def _plugin_list(args: dict) -> dict:
    return {"ok": True, "plugins": [{"id": p["id"], "name": p.get("name"), "desc": p.get("desc")}
                                     for p in plugins.load_all()]}


def _plugin_run(args: dict) -> dict:
    return plugins.run(str(args.get("id") or ""), args.get("args") or {})


def _remember(args: dict) -> dict:
    return memory.add_fact(str(args.get("text") or ""), str(args.get("tags") or ""), "talk")


def _recall(args: dict) -> dict:
    return {"ok": True, "facts": memory.search_facts(str(args.get("query") or ""), 6)}


def _remind_at(args: dict) -> dict:
    text = str(args.get("text") or "").strip()
    when = str(args.get("when") or "").strip()
    due = memory.parse_when(when)
    if due is None:
        return {"ok": False, "error": "没听懂时间：%s（可以说「今晚八点」「明天七点半」「30分钟后」）" % when}
    res = memory.add_reminder(text, due)
    if res.get("ok"):
        import datetime as _dt

        res["at"] = _dt.datetime.fromtimestamp(due).strftime("%m-%d %H:%M")
    return res


def _list_reminders(args: dict) -> dict:
    import datetime as _dt

    items = memory.list_reminders()
    for it in items:
        it["at"] = _dt.datetime.fromtimestamp(it["due"]).strftime("%m-%d %H:%M")
    return {"ok": True, "reminders": items}


HANDLERS = {
    "remind_at": _remind_at,
    "list_reminders": _list_reminders,
    "remember": _remember,
    "recall": _recall,
    "plugin_list": _plugin_list,
    "plugin_run": _plugin_run,
    "install_component": _install_component,
    "list_components": _list_components,
    "list_models": _models,
    "web_fetch": _fetch,
}

SPECS = [
    {
        "type": "function",
        "function": {
            "name": "list_components",
            "description": "查看有哪些可安装的组件（模型/服务/插件）以及装没装。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "install_component",
            "description": ("安装一个组件。主人说「帮我装语音」「要能看图」这类需求时调用。"
                            "装完提醒他重启面板。"),
            "parameters": {
                "type": "object",
                "properties": {"id": {"type": "string", "description": "组件 id"}},
                "required": ["id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remember",
            "description": ("把一件值得长期记住的事写进记忆。主人说了自己的习惯、安排、"
                            "喜好、重要日期时调用。一句话，别写太长。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "一句话事实"},
                    "tags": {"type": "string", "description": "标签，逗号分隔，可空"},
                },
                "required": ["text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "recall",
            "description": "想起以前记过的事。回答前不确定时可以查一下。",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "remind_at",
            "description": ("设一个提醒。主人说「提醒我」「到点叫我」「X 点记得」时调用。"
                            "when 用他自己的说法即可（今晚八点 / 明天七点半 / 30分钟后）。"),
            "parameters": {
                "type": "object",
                "properties": {
                    "text": {"type": "string", "description": "提醒内容"},
                    "when": {"type": "string", "description": "时间，自然语言"},
                },
                "required": ["text", "when"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_reminders",
            "description": "看看还有哪些提醒没到点。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "plugin_list",
            "description": "看看装了哪些插件。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "plugin_run",
            "description": "运行一个插件，比如查天气。",
            "parameters": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "插件 id"},
                    "args": {"type": "object", "description": "插件参数"},
                },
                "required": ["id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_models",
            "description": "看看本地有哪些 Live2D 模型可用。",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "web_fetch",
            "description": "抓一个网页的文本内容（只读）。",
            "parameters": {
                "type": "object",
                "properties": {"url": {"type": "string"}},
                "required": ["url"],
            },
        },
    },
]


def run_tool(name: str, args: dict) -> str:
    fn = HANDLERS.get(name)
    if not fn:
        return json.dumps({"ok": False, "error": "未知工具 %s" % name}, ensure_ascii=False)
    try:
        return json.dumps(fn(args or {}), ensure_ascii=False)
    except Exception as exc:  # noqa: BLE001
        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)


TOOL_HINTS = """你可以用这些工具：
- remember：主人提到习惯/安排/喜好/重要日期时，一句话记下来
- recall：不确定以前的事就查，别乱猜
- remind_at / list_reminders：设提醒、看还没到点的提醒
- list_components / install_component：主人要加功能（语音、看图、画图）时，先看清单再装，装完提醒重启
- list_models：查本地 Live2D 模型
- web_fetch：读网页
装东西前先说一句要装什么、多大，别不问就下几百 MB。"""
