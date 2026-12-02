# -*- coding: utf-8 -*-
"""澪 · 组件（模型/服务/插件）按需下载与安装。

设计：
- 仓库里不带任何大模型，只带「清单」config/components.json
- 每个组件声明：怎么装（pip / git / 下载 / 解压 / modelscope）、怎么判断已装
- 安装过程在后台线程里跑，进度写进内存，前端轮询
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from .config import COMPONENTS_DIR, ROOT, ensure_dirs, load_components, save_components

_PROGRESS: dict[str, dict] = {}
_LOCK = threading.Lock()

DEFAULT_REGISTRY = {
    "components": [
        {
            "id": "asr",
            "name": "语音识别（faster-whisper）",
            "kind": "pip",
            "size": "约 150 MB（模型另下）",
            "desc": "把语音转成文字。装好后在面板里点麦克风就能说话。",
            "pip": ["faster-whisper"],
            "check": {"type": "module", "name": "faster_whisper"},
        },
        {
            "id": "tts",
            "name": "语音合成（GPT-SoVITS）",
            "kind": "git",
            "size": "仓库约 300 MB + 模型 2~4 GB",
            "desc": "让她出声。需要单独准备角色音色模型。",
            "git": "https://github.com/RVC-Boss/GPT-SoVITS",
            "target": "components/GPT-SoVITS",
            "check": {"type": "path", "path": "components/GPT-SoVITS"},
        },
        {
            "id": "vision",
            "name": "视觉（Qwen2.5-VL-7B）",
            "kind": "modelscope",
            "size": "约 16 GB（4bit 更小）",
            "desc": "让她能看图、看视频截图。",
            "repo": "Qwen/Qwen2.5-VL-7B-Instruct",
            "target": "models/qwen2.5-vl-7b",
            "check": {"type": "path", "path": "models/qwen2.5-vl-7b"},
        },
        {
            "id": "comfy",
            "name": "画图（ComfyUI）",
            "kind": "git",
            "size": "仓库约 1 GB + 模型自选",
            "desc": "让她能画图。模型需要另外放。",
            "git": "https://github.com/comfyanonymous/ComfyUI",
            "target": "components/ComfyUI",
            "check": {"type": "port", "port": 8188},
        },
        {
            "id": "ollama_run",
            "name": "Ollama 运行时",
            "kind": "ollama_runtime",
            "size": "约 700 MB",
            "desc": "本地跑大模型需要它。装完这一项，再装下面的模型。",
            "check": {"type": "ollama_ready"},
        },
        {
            "id": "model_local",
            "name": "本地对话模型（27B）",
            "kind": "ollama_pull",
            "size": "约 17 GB",
            "desc": ("拉一个本地模型，装好后在设置里勾「用本地模型」。"
                     "模型名在 config/components.json 里改（默认占位，需要你填真实仓库名）。"),
            "model": "lingdang-27b",
            "check": {"type": "ollama_model", "name": "lingdang"},
        },
        {
            "id": "live2d",
            "name": "Live2D 模型",
            "kind": "manual",
            "size": "视模型而定",
            "desc": ("把你自己拥有使用权的模型解压到 assets/models/ 下，"
                     "文件夹里要有 *.model3.json。"),
            "check": {"type": "glob", "pattern": "models/**/model3.json"},
        },
        {
            "id": "plugin_weather",
            "name": "示例插件（天气）",
            "kind": "plugin",
            "size": "几 KB",
            "desc": "演示插件格式，装好后可以直接问她天气。",
            "plugin": "weather",
            "check": {"type": "path", "path": "assets/plugins/weather.json"},
        },
    ]
}


# ---------------------------------------------------------------- 注册表
def registry() -> list[dict]:
    """读清单；内置组件有新增时自动补齐（老用户的 config 不会缺项）。"""
    ensure_dirs()
    data = load_components()
    comps = list(data.get("components") or [])
    known = {c.get("id") for c in comps}
    changed = not comps
    for d in DEFAULT_REGISTRY["components"]:
        if d["id"] not in known:
            comps.append(d)
            changed = True
    if changed:
        save_components({"components": comps})
    return comps


def get_component(cid: str) -> dict | None:
    for c in registry():
        if c.get("id") == cid:
            return c
    return None


# ---------------------------------------------------------------- 检测
def _check_installed(comp: dict) -> tuple[bool, str]:
    chk = comp.get("check") or {}
    kind = chk.get("type")
    if kind == "path":
        p = ROOT / chk.get("path", "")
        return p.exists(), str(p)
    if kind == "glob":
        hits = list(ROOT.glob(chk.get("pattern", "")))
        return bool(hits), (str(hits[0]) if hits else "")
    if kind == "module":
        try:
            __import__(chk.get("name", ""))
            return True, "已安装"
        except Exception:
            return False, ""
    if kind == "ollama_model":
        try:
            out = subprocess.run(["ollama", "list"], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=25).stdout
        except Exception:
            return False, "没装 ollama"
        want = str(chk.get("name") or "")
        hit = [line for line in out.splitlines() if want and want in line]
        return bool(hit), (hit[0].split()[0] if hit else "")

    if kind == "ollama_ready":
        import socket

        try:
            with socket.create_connection(("127.0.0.1", 11434), timeout=0.6):
                return True, "Ollama 在运行"
        except OSError:
            pass
        try:
            out = subprocess.run(["ollama", "--version"], capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=20).stdout
            return bool(out.strip()), out.strip()
        except Exception:
            return False, ""

    if kind == "port":
        import socket

        try:
            with socket.create_connection(("127.0.0.1", int(chk.get("port", 0))), timeout=0.4):
                return True, "端口在监听"
        except OSError:
            return False, ""
    return False, ""


def status() -> list[dict]:
    out = []
    for c in registry():
        installed, where = _check_installed(c)
        prog = _PROGRESS.get(c["id"], {})
        out.append({
            "id": c["id"], "name": c.get("name", c["id"]), "kind": c.get("kind"),
            "size": c.get("size", ""), "desc": c.get("desc", ""),
            "installed": installed, "where": where,
            "busy": prog.get("busy", False), "progress": prog.get("progress", 0),
            "message": prog.get("message", ""),
        })
    return out


# ---------------------------------------------------------------- 安装
def _set(cid: str, **kw) -> None:
    with _LOCK:
        cur = _PROGRESS.setdefault(cid, {"busy": False, "progress": 0, "message": ""})
        cur.update(kw)


def _pip(args: list[str]) -> None:
    subprocess.run([sys.executable, "-m", "pip", "install", *args], check=True)


def _download(url: str, dest: Path, cid: str) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "mio-installer/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r, tmp.open("wb") as fh:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1024 * 256)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if total:
                _set(cid, progress=int(done * 100 / total), message="下载中")
    tmp.replace(dest)


def _install(comp: dict, cid: str) -> None:
    kind = comp.get("kind")
    target = ROOT / (comp.get("target") or ("components/" + cid))
    if kind == "pip":
        _set(cid, message="安装依赖")
        _pip(comp.get("pip") or [])
        _set(cid, message="提示：模型文件需要另外下载", progress=100)
    elif kind == "git":
        _set(cid, message="克隆仓库")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        subprocess.run(["git", "clone", "--depth", "1", comp["git"], str(target)], check=True)
        _set(cid, message="仓库已就绪", progress=100)
    elif kind == "download":
        _set(cid, message="下载")
        _download(comp["url"], target, cid)
        _set(cid, message="完成", progress=100)
    elif kind == "zip":
        _set(cid, message="下载压缩包")
        zpath = COMPONENTS_DIR / (cid + ".zip")
        _download(comp["url"], zpath, cid)
        _set(cid, message="解压")
        target.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zpath) as zf:
            zf.extractall(target)
        zpath.unlink(missing_ok=True)
        _set(cid, message="完成", progress=100)
    elif kind == "modelscope":
        _set(cid, message="安装 modelscope")
        _pip(["modelscope"])
        _set(cid, message="下载模型（很大，请耐心）")
        target.mkdir(parents=True, exist_ok=True)
        subprocess.run([sys.executable, "-c",
                        "from modelscope import snapshot_download;"
                        f"snapshot_download({comp['repo']!r}, local_dir={str(target)!r})"],
                       check=True)
        _set(cid, message="完成", progress=100)
    elif kind == "plugin":
        from . import plugins as _plugins

        _set(cid, message="生成插件")
        res = _plugins.install_sample()
        _set(cid, message=res.get("msg", "完成"), progress=100)
    elif kind == "ollama_runtime":
        _set(cid, message="安装 Ollama 运行时（约 700 MB）")
        subprocess.run(["winget", "install", "--id", "Ollama.Ollama", "--silent",
                        "--accept-package-agreements", "--accept-source-agreements"],
                       check=False, timeout=1800)
        for _ in range(30):
            time.sleep(2)
            ok, _where = _check_installed(comp)
            if ok:
                _set(cid, message="运行时已就绪", progress=100)
                return
        _set(cid, message="装完了但没检测到，重启面板再试", progress=60)
    elif kind == "ollama_pull":
        model = str(comp.get("model") or os.environ.get("MIO_OLLAMA_MODEL") or "")
        if not model:
            raise RuntimeError("没配置要拉的模型名（改 config/components.json 的 model 字段）")
        _set(cid, message="拉取模型 " + model + "（很大，慢慢等）")
        proc = subprocess.Popen(["ollama", "pull", model], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace", bufsize=1)
        last = ""
        for line in proc.stdout:  # type: ignore[union-attr]
            line = (line or "").strip()
            if not line:
                continue
            last = line
            import re as _re

            m = _re.search(r"(\d{1,3})%", line)
            if m:
                _set(cid, progress=min(99, int(m.group(1))), message="拉取中 " + m.group(1) + "%")
        proc.wait()
        if proc.returncode == 0:
            _set(cid, message="模型已就绪", progress=100)
        else:
            raise RuntimeError("拉取失败：" + last[:120])
    elif kind == "manual":
        _set(cid, message="这个需要手动放：%s" % comp.get("desc", ""), progress=0)
        return
    else:
        raise RuntimeError("未知安装方式：%s" % kind)


def install(cid: str) -> dict:
    comp = get_component(cid)
    if not comp:
        return {"ok": False, "error": "没有这个组件：%s" % cid}
    cur = _PROGRESS.get(cid, {})
    if cur.get("busy"):
        return {"ok": False, "error": "已经在装了"}

    def run():
        _set(cid, busy=True, progress=0, message="开始")
        try:
            _install(comp, cid)
        except Exception as exc:  # noqa: BLE001
            _set(cid, message="失败：%s" % exc, progress=0)
        finally:
            _set(cid, busy=False)

    threading.Thread(target=run, daemon=True).start()
    return {"ok": True, "msg": "开始安装 %s" % comp.get("name", cid)}


def uninstall(cid: str) -> dict:
    comp = get_component(cid)
    if not comp:
        return {"ok": False, "error": "没有这个组件"}
    target = ROOT / (comp.get("target") or ("components/" + cid))
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
        return {"ok": True, "msg": "已删除 %s" % target}
    return {"ok": True, "msg": "本来就没装"}
