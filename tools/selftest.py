# -*- coding: utf-8 -*-
"""澪 · 本地验收测试（对一个运行中的实例跑全套检查）。

用法：
    python tools/selftest.py http://127.0.0.1:8910 8911
"""
from __future__ import annotations

import asyncio
import json
import sys
import time
import urllib.error
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8910").rstrip("/")
WSPORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8911
PIN = "135790"

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(("  PASS  " if ok else "  FAIL  ") + name + ("  — " + detail if detail and not ok else ""), flush=True)


def http(method: str, path: str, payload: dict | None = None, raw: bool = False):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            body = r.read()
            return r.status, (body if raw else json.loads(body.decode("utf-8", "replace") or "{}"))
    except urllib.error.HTTPError as exc:
        body = exc.read()
        try:
            return exc.code, json.loads(body.decode("utf-8", "replace") or "{}")
        except Exception:
            return exc.code, {"raw": body[:200]}


def ws_talk(text: str, timeout: float = 120) -> str:
    import websockets

    async def _run():
        async with websockets.connect("ws://127.0.0.1:%d" % WSPORT,
                                      ping_interval=None, max_size=None) as ws:
            await ws.send(json.dumps({"type": "say", "text": text}, ensure_ascii=False))
            t0 = time.time()
            while time.time() - t0 < timeout:
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=30)
                except asyncio.TimeoutError:
                    return ""
                m = json.loads(raw)
                if m.get("type") == "bubble":
                    return m.get("text") or ""
            return ""

    return asyncio.run(_run())


def main() -> int:
    print("== 1. 静态资源 ==")
    code, _ = http("GET", "/panel.html", raw=True)
    check("panel.html 可访问", code == 200, str(code))
    for path in ("/ui/panel.js", "/ui/panel.css", "/ui/vendor/pixi.min.js",
                 "/ui/vendor/live2dcubismcore.min.js", "/ui/icon.png"):
        code, _ = http("GET", path, raw=True)
        check("静态 " + path, code == 200, str(code))

    print("== 2. 模型 ==")
    code, data = http("GET", "/api/models")
    models = (data or {}).get("models") or []
    check("模型列表非空", bool(models), str(models))
    if models:
        code, _ = http("GET", "/" + models[0], raw=True)
        check("model3.json 可访问", code == 200, str(code))
        code, _ = http("GET", "/assets/models/mio/%E6%B0%B4%E8%89%B2%E5%B0%8F%E5%85%94.4096/texture_00.png", raw=True)
        check("中文路径纹理可访问", code == 200, str(code))

    print("== 3. PIN ==")
    code, data = http("GET", "/api/state")
    has_pin = bool((data or {}).get("has_pin"))
    if not has_pin:
        code, data = http("POST", "/api/pin/setup", {"pin": "abcd"})
        check("非数字 PIN 被拒", code == 200 and not data.get("ok"), str(data))
        code, data = http("POST", "/api/pin/setup", {"pin": "123"})
        check("太短 PIN 被拒", code == 200 and not data.get("ok"), str(data))
        code, data = http("POST", "/api/pin/setup", {"pin": PIN})
        check("设置 PIN 成功", bool(data.get("ok")), str(data))
    code, data = http("POST", "/api/pin/verify", {"pin": "000000"})
    check("错误 PIN 被拒", not data.get("ok"), str(data))
    code, data = http("POST", "/api/pin/verify", {"pin": PIN})
    check("正确 PIN 解锁", bool(data.get("ok")), str(data))

    print("== 4. 设置 ==")
    import os as _os
    key = _os.environ.get("MIO_TEST_KEY", "").strip()
    if key:
        endpoint = _os.environ.get("MIO_TEST_ENDPOINT", "https://api.deepseek.com/v1")
        model = _os.environ.get("MIO_TEST_MODEL", "deepseek-flash")
        code, data = http("POST", "/api/settings",
                          {"settings": {"endpoint": endpoint, "model": model, "api_key": key}})
        check("写入 API Key", bool(data.get("ok")), str(data))
    code, data = http("GET", "/api/settings")
    s = (data or {}).get("settings") or {}
    check("设置可读", code == 200, str(code))
    code, data = http("POST", "/api/settings", {"settings": {"owner": "测试爸爸"}})
    check("管理员可改设置", bool(data.get("ok")), str(data))
    code, data = http("GET", "/api/settings")
    check("设置已生效", ((data or {}).get("settings") or {}).get("owner") == "测试爸爸")

    print("== 5. 语音 ==")
    code, data = http("GET", "/api/tts/voices")
    check("音色列表可用", bool(data.get("available")) and len(data.get("voices") or []) > 0)
    code, body = http("POST", "/api/tts", {"text": "测试一下语音"}, raw=True)
    check("TTS 返回音频", code == 200 and len(body) > 3000, "%s / %d 字节" % (code, len(body)))

    print("== 6. 记忆 ==")
    code, data = http("GET", "/api/memory")
    check("记忆统计可读", code == 200 and "stats" in (data or {}), str(data))
    code, data = http("GET", "/api/memory/facts")
    check("事实列表可读", code == 200)

    print("== 7. 组件 ==")
    code, data = http("GET", "/api/components")
    comps = (data or {}).get("components") or []
    check("组件列表非空", len(comps) >= 5, "共 %d" % len(comps))
    ids = [c["id"] for c in comps]
    check("含 plugin_weather", "plugin_weather" in ids, str(ids))
    code, data = http("POST", "/api/components/install", {"id": "plugin_weather"})
    check("可安装插件组件", bool(data.get("ok")), str(data))
    time.sleep(3)
    code, data = http("GET", "/api/components")
    installed = [c["id"] for c in ((data or {}).get("components") or []) if c.get("installed")]
    check("插件已装上", "plugin_weather" in installed, str(installed))

    print("== 7.5 提醒 ==")
    code, data = http("GET", "/api/reminders")
    check("提醒列表可读", code == 200 and "reminders" in (data or {}), str(data))
    code, data = http("POST", "/api/reminders/add", {"text": "验收测试提醒", "when": "10分钟后"})
    check("可添加提醒", bool(data.get("ok")), str(data))
    rid = data.get("id") if isinstance(data, dict) else None
    code, data = http("GET", "/api/reminders")
    names = [r["text"] for r in ((data or {}).get("reminders") or [])]
    check("提醒已进入列表", "验收测试提醒" in names, str(names))
    code, data = http("POST", "/api/reminders/add", {"text": "坏时间", "when": "随便说说"})
    check("无法解析的时间被拒", not data.get("ok"), str(data))
    if rid:
        code, data = http("POST", "/api/reminders/delete", {"id": rid})
        check("可删除提醒", bool(data.get("ok")), str(data))

    print("== 7.8 主动关心 ==")
    code, data = http("GET", "/api/proactive/try?kind=miss")
    check("能生成想念的话", bool(data.get("ok")) and bool((data.get("text") or "").strip()),
          str(data)[:120])
    code, data = http("GET", "/api/proactive/try?kind=morning")
    check("能生成早安的话", bool((data.get("text") or "").strip()), str(data)[:80])

    print("== 8. 自动启动 ==")
    code, data = http("GET", "/api/autostart")
    check("自启状态可读", code == 200 and "enabled" in (data or {}), str(data))

    print("== 9. 对话 ==")
    reply = ws_talk("你好，简单介绍一下你自己，一句话就行")
    check("能收到回复", bool(reply), (reply or "")[:40])
    if reply:
        print("      回复:", reply[:60].replace("\n", " "))

    print("\n== 结果 ==")
    bad = [r for r in results if not r[1]]
    print("共 %d 项，通过 %d，失败 %d" % (len(results), len(results) - len(bad), len(bad)))
    for name, _, detail in bad:
        print("  ✗", name, detail)
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
