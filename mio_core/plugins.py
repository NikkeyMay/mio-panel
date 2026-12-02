# -*- coding: utf-8 -*-
"""澪 · 插件：一个 JSON 就是一个能力，放在 assets/plugins/。

格式：
{
  "id": "weather",
  "name": "天气",
  "desc": "查某地天气",
  "kind": "http_get",
  "url": "https://wttr.in/{city}?format=3",
  "params": {"city": {"desc": "城市名", "default": "Beijing"}}
}
"""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from .config import PLUGINS, ensure_dirs

SAMPLE_WEATHER = {
    "id": "weather",
    "name": "天气",
    "desc": "查某个城市的天气（wttr.in）",
    "kind": "http_get",
    "url": "https://wttr.in/{city}?format=3&lang=zh",
    "params": {"city": {"desc": "城市名，中文或英文都行", "default": "Beijing"}},
}


def load_all() -> list[dict]:
    ensure_dirs()
    out = []
    for p in sorted(PLUGINS.glob("*.json")):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if data.get("id"):
            data["_path"] = str(p)
            out.append(data)
    return out


def install_sample() -> dict:
    ensure_dirs()
    target = PLUGINS / "weather.json"
    target.write_text(json.dumps(SAMPLE_WEATHER, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "msg": "示例插件已生成：%s" % target}


def run(plugin_id: str, args: dict) -> dict:
    plugin = next((p for p in load_all() if p.get("id") == plugin_id), None)
    if not plugin:
        return {"ok": False, "error": "没有这个插件：%s" % plugin_id}
    kind = plugin.get("kind")
    if kind == "http_get":
        params = {}
        for name, meta in (plugin.get("params") or {}).items():
            params[name] = str((args or {}).get(name) or (meta or {}).get("default", ""))
        url = plugin.get("url", "")
        try:
            url = url.format(**{k: urllib.parse.quote(v) for k, v in params.items()})
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": "参数不对：%s" % exc}
        req = urllib.request.Request(url, headers={"User-Agent": "mio-plugin/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                text = r.read(20_000).decode("utf-8", "replace")
            return {"ok": True, "url": url, "text": text[:1500]}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}
    return {"ok": False, "error": "不支持的插件类型：%s" % kind}
