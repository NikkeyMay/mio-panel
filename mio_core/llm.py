# -*- coding: utf-8 -*-
"""澪 · 对话模型客户端（任何 OpenAI 兼容接口）。"""
from __future__ import annotations

import json
import shutil
import ssl
import subprocess
import time
import urllib.error
import urllib.request


class LLMError(RuntimeError):
    pass


def _ssl_context() -> ssl.SSLContext:
    """优先用 certifi 的 CA 包，避免 Windows 证书链不全导致 SSL EOF。"""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _via_curl(url: str, body: bytes, key: str, timeout: int) -> dict:
    """回退通道：有些网络会把 Python 的 TLS 握手重置，但系统 curl 能过。"""
    curl = shutil.which("curl") or "curl.exe"
    cmd = [curl, "-sS", "--max-time", str(timeout), "-X", "POST", url,
           "-H", "Content-Type: application/json",
           "-H", "Authorization: Bearer " + key,
           "--data-binary", "@-"]
    proc = subprocess.run(cmd, input=body, capture_output=True, timeout=timeout + 5)
    if proc.returncode != 0:
        raise LLMError("curl 也失败了（%d）：%s"
                       % (proc.returncode, proc.stderr.decode("utf-8", "replace")[:160]))
    return json.loads(proc.stdout.decode("utf-8", "replace"))


def chat(messages: list[dict], settings: dict, tools: list[dict] | None = None,
         timeout: int = 90) -> dict:
    """返回 {"text": ..., "tool_calls": [...]}"""
    endpoint = (settings.get("endpoint") or "").rstrip("/")
    key = settings.get("api_key") or ""
    if not endpoint or not key:
        raise LLMError("还没填接口地址或 Key（在设置里填）")

    payload = {
        "model": settings.get("model") or "deepseek-chat",
        "messages": messages,
        "temperature": float(settings.get("temperature", 0.8)),
        "max_tokens": int(settings.get("max_tokens", 800) if not settings.get("local_reasoning") else 1600),
        "stream": False,
    }
    if tools:
        payload["tools"] = tools
        payload["tool_choice"] = "auto"

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint + "/chat/completions", data=body, method="POST",
        headers={"Content-Type": "application/json",
                 "Authorization": "Bearer " + key})

    last_exc: Exception | None = None
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r:
                data = json.loads(r.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:300]
            except Exception:
                pass
            raise LLMError("接口返回 %s：%s" % (exc.code, detail)) from None
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt == 1:
                time.sleep(0.8)
                continue
            # 第二次仍失败：换 curl 通道再试一次
            try:
                data = _via_curl(endpoint + "/chat/completions", body, key, timeout)
                break
            except Exception as exc2:  # noqa: BLE001
                raise LLMError("连不上接口：%s；curl：%s" % (exc, exc2)) from None
    else:
        raise LLMError("连不上接口：%s" % last_exc)

    choice = (data.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    text = (msg.get("content") or "").strip()
    if not text:
        # 有些本地推理模型把正文放在 reasoning 里（ollama / 深度思考模型）
        text = (msg.get("reasoning") or msg.get("reasoning_content") or "").strip()
    return {"text": text, "tool_calls": msg.get("tool_calls") or []}
