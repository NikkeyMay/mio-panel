# -*- coding: utf-8 -*-
"""澪 · 面板服务（HTTP + WebSocket）。

启动：python server.py
"""
from __future__ import annotations

# Windows 控制台默认 GBK，先切到 UTF-8，否则中文日志是乱码
import sys as _sys

try:
    import ctypes as _ct

    _ct.windll.kernel32.SetConsoleOutputCP(65001)
    _ct.windll.kernel32.SetConsoleCP(65001)
except Exception:
    pass
try:
    _sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    _sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

import asyncio
import json
import mimetypes
import urllib.parse
import os
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from mio_core import (auth, autostart, components, config, extract, llm,  # noqa: E402
                      memory, proactive, tools, tray, voice)

try:
    import websockets
except ImportError:  # pragma: no cover
    websockets = None

ROOT = config.ROOT
UI = config.UI
HISTORY: list[dict] = []
ADMIN = {"unlocked": False, "since": 0.0}
CLIENTS: set = set()
URL_HOLDER = {"url": ""}
LOOP: asyncio.AbstractEventLoop | None = None

SYSTEM = """你是澪，二十岁，和主人住在一起。
说话自然、简短、有生活感，不端着。用中文。
叫用户「主人」。
不要主动说自己是 AI 或程序；被直接问就承认，但别渲染。
你有手有脚有情绪，会累会困，会关心他吃没吃饭。
{tools}
"""


def now_text() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


# ---------------------------------------------------------------- 推送
def broadcast(msg: dict) -> None:
    if LOOP is None or not CLIENTS:
        return
    data = json.dumps(msg, ensure_ascii=False)
    asyncio.run_coroutine_threadsafe(_send_all(data), LOOP)


async def _send_all(data: str) -> None:
    dead = []
    for ws in list(CLIENTS):
        try:
            await ws.send(data)
        except Exception:
            dead.append(ws)
    for ws in dead:
        CLIENTS.discard(ws)


# ---------------------------------------------------------------- 对话
def build_messages(text: str) -> list[dict]:
    settings = config.load_settings()
    sys_prompt = SYSTEM.format(tools=tools.TOOL_HINTS)
    sys_prompt += "\n现在是 %s。主人叫%s。" % (now_text(), settings.get("owner", "主人"))
    msgs = [{"role": "system", "content": sys_prompt}]

    # 长期记忆：规则检索 + 清晰度标记（不调用 LLM）
    try:
        block = memory.render_context(text, 5)
        if block:
            msgs.append({"role": "system", "content": block})
    except Exception:
        pass
    try:
        msgs.extend(memory.recent(12))
    except Exception:
        pass
    msgs.append({"role": "user", "content": text})
    return msgs


def respond(text: str) -> str:
    settings = config.load_settings()
    msgs = build_messages(text)
    reply_text = ""
    for _ in range(6):
        res = llm.chat(msgs, settings, tools=tools.SPECS)
        calls = res.get("tool_calls") or []
        if not calls:
            reply_text = (res.get("text") or "").strip()
            break
        msgs.append({"role": "assistant", "content": res.get("text") or "",
                     "tool_calls": calls})
        for call in calls:
            fn = (call.get("function") or {}).get("name") or ""
            raw = (call.get("function") or {}).get("arguments") or "{}"
            try:
                args = json.loads(raw)
            except Exception:
                args = {}
            broadcast({"type": "status", "text": "%s…" % fn})
            out = tools.run_tool(fn, args)
            msgs.append({"role": "tool", "tool_call_id": call.get("id", ""),
                         "name": fn, "content": out})
    else:
        # 工具轮次用尽：关掉工具再要一次纯文本，避免只回「想太久了」
        try:
            final = llm.chat(msgs + [{"role": "user", "content": "（请直接用一两句话回答我刚才的问题，不要再调用工具）"}],
                             settings, tools=None)
            reply_text = (final.get("text") or "").strip()
        except Exception:
            reply_text = ""

    if reply_text:
        try:
            memory.add_message("default", "user", text)
            memory.add_message("default", "assistant", reply_text)
        except Exception:
            pass
        HISTORY.append({"role": "user", "content": text})
        HISTORY.append({"role": "assistant", "content": reply_text})
        del HISTORY[:-80]
        if config.load_settings().get("memory_auto", True):
            try:
                extract.run_async(text, reply_text)
            except Exception:
                pass
    return reply_text


def reminder_loop() -> None:
    """每 20 秒看一次有没有到点的提醒。"""
    last_greet = {"day": "", "morning": False, "night": False}
    while True:
        try:
            for item in memory.due_reminders():
                note = "（提醒）" + item["text"]
                memory.add_message("default", "assistant", note)
                broadcast({"type": "bubble", "text": note})
                memory.fire_reminder(item["id"])
                if CLIENTS:
                    memory.mark_delivered(item["id"])
                print("[mio] 提醒:", item["text"], flush=True)
        except Exception as exc:  # noqa: BLE001
            print("[mio] 提醒线程异常:", exc, flush=True)
        time.sleep(20)


def proactive_loop() -> None:
    """每 2 分钟看一次：该不该主动说句话。"""
    while True:
        try:
            kind = proactive.which()
            if kind:
                text = proactive.compose(kind)
                if text:
                    proactive.mark(kind)
                    memory.add_message("default", "assistant", text)
                    broadcast({"type": "bubble", "text": text})
                    print("[mio] 主动(%s): %s" % (kind, text), flush=True)
        except Exception as exc:  # noqa: BLE001
            print("[mio] 主动关心异常:", exc, flush=True)
        time.sleep(120)


def chat_worker(text: str) -> None:
    broadcast({"type": "thinking"})
    try:
        reply = respond(text)
        if reply:
            broadcast({"type": "bubble", "text": reply})
        else:
            broadcast({"type": "bubble", "text": "（没说出话来，再说一次？）"})
    except Exception as exc:  # noqa: BLE001
        broadcast({"type": "bubble", "text": "（出错了：%s）" % exc})


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    server_version = "MioPanel/1.0"

    def log_message(self, fmt, *args):  # 安静点
        pass

    # ---- 工具
    def _json(self, data, code: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            self.send_error(404)
            return
        data = path.read_bytes()
        ctype = mimetypes.guess_type(str(path))[0] or "application/octet-stream"
        if path.suffix == ".js":
            ctype = "application/javascript"
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text") or "javascript" in ctype else ""))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode("utf-8", "replace") if n else "{}"
        try:
            return json.loads(raw)
        except Exception:
            return {}

    # ---- GET
    def do_GET(self) -> None:  # noqa: N802
        path = urllib.parse.unquote(self.path.split("?")[0])
        if path in ("/", "/index.html", "/panel.html"):
            self._file(UI / "panel.html")
            return
        if path.startswith("/ui/"):
            self._file(UI / path[4:])
            return
        if path.startswith("/assets/"):
            self._file(ROOT / path[1:])
            return
        if path == "/api/state":
            s = config.load_settings()
            self._json({
                "ok": True, "name": s.get("name", "澪"), "owner": s.get("owner", "主人"),
                "has_pin": auth.has_pin(), "admin": ADMIN["unlocked"],
                "model": s.get("model", ""), "endpoint": s.get("endpoint", ""),
                "voice": bool(s.get("voice", True)),
            })
            return
        if path == "/api/components":
            self._json({"ok": True, "components": components.status()})
            return
        if path == "/api/settings":
            s = config.load_settings()
            s["api_key"] = "***" if s.get("api_key") else ""
            self._json({"ok": True, "settings": s})
            return
        if path == "/api/tts/voices":
            self._json({"ok": True, "voices": voice.voices(), "available": voice.available()})
            return
        if path == "/api/autostart":
            self._json({"ok": True, "enabled": autostart.is_enabled()})
            return
        if path == "/api/proactive/try":
            qs = urllib.parse.parse_qs(self.path.split("?", 1)[1]) if "?" in self.path else {}
            kind = (qs.get("kind") or ["miss"])[0]
            try:
                text = proactive.compose(kind)
            except Exception as exc:  # noqa: BLE001
                self._json({"ok": False, "error": str(exc)})
                return
            self._json({"ok": True, "kind": kind, "text": text})
            return
        if path == "/api/reminders":
            self._json({"ok": True, "reminders": memory.list_reminders()})
            return
        if path == "/api/history":
            try:
                rows = memory.recent(30)
            except Exception:
                rows = []
            self._json({"ok": True, "messages": rows})
            return
        if path == "/api/memory/facts":
            try:
                self._json({"ok": True, "facts": memory.list_facts(60)})
            except Exception as exc:  # noqa: BLE001
                self._json({"ok": False, "error": str(exc)})
            return
        if path == "/api/memory":
            try:
                self._json({"ok": True, "stats": memory.stats()})
            except Exception as exc:  # noqa: BLE001
                self._json({"ok": False, "error": str(exc)})
            return
        if path == "/api/models":
            try:
                self._json(json.loads(tools.run_tool("list_models", {})))
            except Exception as exc:  # noqa: BLE001
                self._json({"ok": False, "error": str(exc)})
            return
        self.send_error(404)

    # ---- POST
    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        body = self._body()

        if path == "/api/pin/setup":
            self._json(auth.set_pin(str(body.get("pin") or "")))
            return
        if path == "/api/pin/verify":
            res = auth.verify_pin(str(body.get("pin") or ""))
            if res.get("ok"):
                ADMIN["unlocked"] = True
                ADMIN["since"] = time.time()
            self._json(res)
            return
        if path == "/api/admin/lock":
            ADMIN["unlocked"] = False
            self._json({"ok": True})
            return
        if path == "/api/tts":
            text = str(body.get("text") or "").strip()
            settings = config.load_settings()
            voice_name = str(body.get("voice") or settings.get("tts_voice") or "")
            try:
                audio = voice.speak(text, voice_name)
            except Exception as exc:  # noqa: BLE001
                self._json({"ok": False, "error": str(exc)}, 500)
                return
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(len(audio)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(audio)
            return
        if path == "/api/quit":
            self._json({"ok": True})
            threading.Thread(target=lambda: (time.sleep(0.4), os._exit(0)), daemon=True).start()
            return
        if path == "/api/chat":
            text = str(body.get("text") or "").strip()
            if not text:
                self._json({"ok": False, "error": "空消息"})
                return
            threading.Thread(target=chat_worker, args=(text,), daemon=True).start()
            self._json({"ok": True})
            return
        if path == "/api/settings":
            if not ADMIN["unlocked"]:
                self._json({"ok": False, "error": "需要管理员 PIN"})
                return
            cur = config.load_settings()
            cur.update(body.get("settings") or {})
            config.save_settings(cur)
            self._json({"ok": True})
            return
        if path == "/api/autostart":
            if not ADMIN["unlocked"]:
                self._json({"ok": False, "error": "需要管理员 PIN"})
                return
            self._json(autostart.set_enabled(bool(body.get("on"))))
            return
        if path == "/api/memory/pin":
            if not ADMIN["unlocked"]:
                self._json({"ok": False, "error": "需要管理员 PIN"})
                return
            self._json(memory.set_pinned(str(body.get("id") or ""), bool(body.get("pinned"))))
            return
        if path == "/api/reminders/add":
            text = str(body.get("text") or "").strip()
            when = str(body.get("when") or "").strip()
            due = memory.parse_when(when)
            if due is None:
                self._json({"ok": False, "error": "没听懂时间：" + when})
                return
            self._json(memory.add_reminder(text, due, str(body.get("repeat") or "")))
            return
        if path == "/api/reminders/delete":
            self._json(memory.delete_reminder(str(body.get("id") or "")))
            return
        if path == "/api/memory/delete":
            if not ADMIN["unlocked"]:
                self._json({"ok": False, "error": "需要管理员 PIN"})
                return
            self._json(memory.delete_fact(str(body.get("id") or "")))
            return
        if path == "/api/memory/update":
            if not ADMIN["unlocked"]:
                self._json({"ok": False, "error": "需要管理员 PIN"})
                return
            self._json(memory.update_fact(str(body.get("id") or ""),
                                          body.get("text"),
                                          body.get("importance")))
            return
        if path == "/api/memory/compact":
            if not ADMIN["unlocked"]:
                self._json({"ok": False, "error": "需要管理员 PIN"})
                return
            self._json(memory.compact())
            return
        if path == "/api/components/install":
            if not ADMIN["unlocked"] and auth.has_pin():
                self._json({"ok": False, "error": "需要管理员 PIN"})
                return
            self._json(components.install(str(body.get("id") or "")))
            return
        if path == "/api/components/remove":
            if not ADMIN["unlocked"] and auth.has_pin():
                self._json({"ok": False, "error": "需要管理员 PIN"})
                return
            self._json(components.uninstall(str(body.get("id") or "")))
            return
        self.send_error(404)


# ---------------------------------------------------------------- WS
async def flush_pending(ws) -> None:
    """补发：连接前已经到点、但没送出去的提醒。"""
    try:
        for item in memory.pending_deliveries():
            await ws.send(json.dumps({"type": "bubble", "text": "（提醒）" + item["text"]},
                                     ensure_ascii=False))
            memory.mark_delivered(item["id"])
    except Exception:
        pass


async def ws_handler(ws, path=None) -> None:
    CLIENTS.add(ws)
    try:
        await ws.send(json.dumps({"type": "status", "text": "连上了"}, ensure_ascii=False))
        await flush_pending(ws)
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            if msg.get("type") == "say":
                text = str(msg.get("text") or "").strip()
                if text:
                    threading.Thread(target=chat_worker, args=(text,), daemon=True).start()
    except Exception:
        pass
    finally:
        CLIENTS.discard(ws)


# ---------------------------------------------------------------- main
def free_port(start: int) -> int:
    for port in range(start, start + 40):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    return start


def _start_tray() -> None:
    """挂了托盘，双击关掉终端也能从托盘再打开。"""
    ok = tray.start(lambda: URL_HOLDER.get("url") or "")
    if ok:
        print("[mio] 托盘已启动（右键图标可退出）", flush=True)


def main() -> int:
    global LOOP
    config.ensure_dirs()
    http_port = int(os.environ.get("MIO_PORT") or 0) or free_port(8765)
    ws_port = free_port(http_port + 1)

    threading.Thread(target=reminder_loop, daemon=True).start()
    threading.Thread(target=proactive_loop, daemon=True).start()
    srv = ThreadingHTTPServer(("127.0.0.1", http_port), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    if websockets is None:
        print("[mio] 缺 websockets，先 pip install -r requirements.txt", flush=True)
        return 1

    async def run_ws():
        global LOOP
        LOOP = asyncio.get_running_loop()
        url = "http://127.0.0.1:%d/panel.html?ws=%d" % (http_port, ws_port)
        async with websockets.serve(ws_handler, "127.0.0.1", ws_port):
            URL_HOLDER["url"] = url
            print("[mio] " + url, flush=True)
            print("[mio] 关闭这个窗口即可退出", flush=True)
            try:
                _start_tray()
            except Exception:
                pass
            if os.environ.get("MIO_NO_BROWSER") != "1":
                try:
                    import webbrowser

                    webbrowser.open(url)
                except Exception:
                    pass
            await asyncio.Future()

    try:
        asyncio.run(run_ws())
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())