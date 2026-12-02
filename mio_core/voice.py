# -*- coding: utf-8 -*-
"""澪 · 语音合成（Edge TTS）。

为什么用它：不用下模型、中文音色自然、几十 KB 的依赖。
想要专属音色可以之后接 GPT-SoVITS，接口留在这里。
"""
from __future__ import annotations

import asyncio
import io

DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"

# 适合陪伴场景的几个中文音色（女声优先）
CURATED = [
    ("zh-CN-XiaoxiaoNeural", "晓晓 · 温柔女声"),
    ("zh-CN-XiaoyiNeural", "晓伊 · 少女音"),
    ("zh-CN-YunxiaNeural", "云夏 · 少年音"),
    ("zh-CN-YunxiNeural", "云希 · 清亮男声"),
    ("zh-CN-liaoning-XiaobeiNeural", "晓北 · 东北话"),
    ("zh-CN-shaanxi-XiaoniNeural", "晓妮 · 陕西话"),
]


def available() -> bool:
    try:
        import edge_tts  # noqa: F401

        return True
    except Exception:
        return False


def voices() -> list[dict]:
    return [{"id": i, "name": n} for i, n in CURATED]


async def _synth(text: str, voice: str, rate: str, volume: str) -> bytes:
    import edge_tts

    buf = io.BytesIO()
    communicate = edge_tts.Communicate(text, voice, rate=rate, volume=volume)
    async for chunk in communicate.stream():
        if chunk.get("type") == "audio":
            buf.write(chunk["data"])
    return buf.getvalue()


def speak(text: str, voice: str = "", rate: str = "+0%", volume: str = "+0%") -> bytes:
    """返回 mp3 字节。失败抛异常。"""
    body = (text or "").strip()
    if not body:
        raise ValueError("空文本")
    if len(body) > 1200:
        body = body[:1200]
    voice = voice or DEFAULT_VOICE
    return asyncio.run(_synth(body, voice, rate, volume))
